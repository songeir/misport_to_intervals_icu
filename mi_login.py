"""One Xiaomi password sign-in per request. Do not store or log responses."""
import hashlib
import json
from urllib.parse import urlsplit

ACCOUNT = "https://account.xiaomi.com/pass/"
SID = "miothealth"


class AuthError(Exception):
    pass


def decode(response):
    response.raise_for_status()
    return json.loads(response.text.lstrip().removeprefix("&&&START&&&"))


async def exchange(client, uid, password):
    if not uid.isascii() or not uid.isdigit() or not password:
        raise AuthError("Check MI_USER_ID and MI_PASSWORD")
    entry = decode(await client.get(ACCOUNT+"serviceLogin",params={"_json":"true","sid":SID}))
    cb = urlsplit(entry.get("callback",""))
    if (not entry.get("_sign") or cb.scheme!="https" or cb.hostname!="sts-hlth.io.mi.com"
            or entry.get("sid",SID)!=SID):
        raise AuthError("Unexpected Xiaomi login form")
    form = {k:entry[k] for k in ("callback","qs","_sign")}
    # Xiaomi's existing sign-in protocol requires this exact representation.
    form.update(sid=SID,user=uid,hash=hashlib.md5(password.encode()).hexdigest().upper())
    response = await client.post(ACCOUNT+"serviceLoginAuth2",params={"_json":"true"},data=form)
    body = decode(response)
    code = str(body.get("code"))
    if body.get("notificationUrl") or body.get("captchaUrl") or code in ("87001","70022"):
        raise AuthError("Xiaomi requires interactive verification. Use MI_PASS_TOKEN.")
    if code!="0":
        raise AuthError("Xiaomi refused login, code "+(code if code.isdecimal() and len(code)<=8 else "unknown"))
    if str(body.get("userId"))!=uid:
        raise AuthError("Xiaomi user ID mismatch")
    token = body.get("passToken") or response.cookies.get("passToken")
    if not isinstance(token,str) or not token:
        raise AuthError("No passToken returned. Use MI_PASS_TOKEN.")
    return token


async def password_token(uid, password):
    import httpx
    try:
        async with httpx.AsyncClient(timeout=25,follow_redirects=False) as client:
            return await exchange(client,uid,password)
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError("Xiaomi login unavailable: "+type(exc).__name__) from None
