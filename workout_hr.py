"""Read the Xiaomi sport record named by a cloud summary. Never request GPS."""
import base64
import hashlib
import struct
from urllib.parse import urlsplit


def suffix(sid, stamp, zone, proto):
    def b64(data):
        return base64.urlsafe_b64encode(data).decode().rstrip("=")
    file_id = struct.pack("<IbB",stamp,zone,128 | proto << 2)
    device = hashlib.sha1(sid.encode(),usedforsecurity=False).digest()
    return b64(file_id)+"_"+b64(device)


def unpack_file(content, key):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7
    def decode(b):
        return base64.urlsafe_b64decode(b+b"===")
    decryptor = Cipher(algorithms.AES(decode(key.encode())),modes.CBC(b"1234567887654321")).decryptor()
    raw = decryptor.update(decode(content.strip().strip(b'"')))+decryptor.finalize()
    unpad = PKCS7(128).unpadder()
    return unpad.update(raw)+unpad.finalize()


async def fetch_record(mi,sid,stamp,zone,proto):
    import httpx
    name = suffix(sid,stamp,zone,proto)
    response = await mi._request("https://hlth.io.mi.com/healthapp","/service/gen_download_url",
        {"did":sid,"items":[{"timestamp":stamp,"suffix":name}]})
    item = response.get(f"{name}_{stamp}") or {}
    if not item.get("obj_key"):
        return None
    url = item["url"]
    u = urlsplit(url)
    if (u.scheme!="https" or u.username is not None or u.port not in (None,443)
            or not (u.hostname or "").endswith((".xiaomi.net",".xiaomi.com",".mi.com",".mi-img.com"))):
        raise ValueError("Unexpected Xiaomi file host")
    async with httpx.AsyncClient(timeout=25,follow_redirects=False) as client:
        data = bytearray()
        async with client.stream("GET",url) as r:
            r.raise_for_status()
            async for chunk in r.aiter_bytes():
                if len(data)+len(chunk)>8388608:
                    raise ValueError("Oversized record")
                data.extend(chunk)
    return unpack_file(bytes(data),item["obj_key"])


def decode_training(raw,stamp,zone,start,end):
    """Xiaomi free training (8). Fail closed on an unfamiliar segment layout."""
    if len(raw)<10:
        raise ValueError("Short record")
    ts,tz,version,proto,mode,mask1,mask2=struct.unpack_from("<IbBBBBB",raw)
    if (ts,tz,proto,mode)!=(stamp,zone,8,0) or version not in (3,4,5):
        raise ValueError("Unsupported record")
    flags=(mask1>>4,mask1&15,mask2>>4,mask2&15)
    if flags[0]&12 != 12:
        return []
    width=sum(bool(f&8) for f in flags)
    header={3:9,4:13,5:19}[version]
    pos=10
    points=[]
    last=start
    while pos<len(raw):
        if pos+header>len(raw):
            raise ValueError("Short segment")
        count,base=struct.unpack_from("<II",raw,pos)
        pos+=header
        stop=pos+count*width
        if not count or base<last or base+count>end+1 or stop>len(raw):
            raise ValueError("Invalid segment")
        for i,bpm in enumerate(raw[pos:stop:width]):
            if 0<bpm<255:
                points.append((base+i,bpm))
        pos=stop
        last=base+count
    return points


async def training_points(mi,row,start,end):
    p=mi._parse_value(row)
    if p.get("proto_type")!=8:
        return []
    ts,zone=p["time"],p["timezone"]
    raw=await fetch_record(mi,row["sid"],ts,zone,8)
    if not raw:
        return []
    points=decode_training(raw,ts,zone,start,end)
    if points and p.get("avg_hrm") and abs(sum(v for _,v in points)/len(points)-p["avg_hrm"])>5:
        raise ValueError("Unexpected heart rate")
    return points
