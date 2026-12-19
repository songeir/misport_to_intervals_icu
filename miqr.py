"""Interactive Xiaomi login for the current authenticated MiSync session."""
import asyncio
import json
import secrets
import time
from urllib.parse import urlsplit

ISSUER = "https://account.xiaomi.com/longPolling/loginUrl"


class LoginError(Exception):
    pass


def account_url(value):
    url = urlsplit(value)
    if (url.scheme != "https" or url.username is not None or url.port not in (443, None)
            or not (url.hostname == "account.xiaomi.com" or
                    (url.hostname or "").endswith(".account.xiaomi.com"))):
        raise LoginError("小米登录地址异常，请稍后重试")
    return value


def payload(response):
    response.raise_for_status()
    data = json.loads(response.text.lstrip().removeprefix("&&&START&&&"))
    if data.get("code", 0) not in (0, "0"):
        raise LoginError("小米未批准本次登录，请重新扫码")
    return data


async def ticket(client):
    req = await client.get(ISSUER, params={
        "sid":"miothealth", "_locale":"zh_CN", "_qrsize":"480", "_hasLogo":"false",
        "qs":"%3Fsid%3Dmiothealth%26_json%3Dtrue", "serviceParam":"",
        "callback":"https://sts-hlth.io.mi.com/healthapp/sts", "_dc":int(time.time()*1000)
    })
    data = payload(req)
    deadline = time.monotonic() + min(300, int(data.get("timeout",300)))
    poll = account_url(data["lp"])
    img = await client.get(account_url(data["qr"]))
    img.raise_for_status()
    if not img.content.startswith(b"\x89PNG\r\n\x1a\n") or len(img.content)>500000:
        raise LoginError("二维码加载失败，请重新获取")
    return img.content, poll, deadline


async def verify(uid, token):
    from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
    mi = MiFitnessCloudAdapter(uid,token,region="cn")
    try:
        if not await mi.connect() or str(mi.user_id) != uid or not await mi.health_check():
            raise LoginError("小米运动健康读取验证失败，原配置未改变")
        return mi.pass_token or token
    finally:
        await mi.close()


class Scan:
    def __init__(self, owner):
        self.owner = owner
        self.id = secrets.token_urlsafe(16)
        self.stage = "loading"
        self.message = "正在向小米申请二维码…"
        self.deadline = time.monotonic()+300
        self.image = None

    def status(self):
        return dict(id=self.id, stage=self.stage, message=self.message,
                    seconds=max(0, int(self.deadline-time.monotonic())))

    async def authorize(self, client, active, validate=verify):
        import httpx
        self.image, poll, self.deadline = await ticket(client)
        self.message = "请使用手机的小米账号扫一扫，并在手机上确认。"
        self.stage = "waiting"
        while active():
            left = self.deadline-time.monotonic()
            if left <= 0:
                break
            try:
                response = await client.get(poll,timeout=min(left,65))
            except httpx.ReadTimeout:
                continue
            if response.status_code in (204,408,502,504):
                await asyncio.sleep(2)
                continue
            if not active() or time.monotonic() >= self.deadline:
                break
            data = payload(response)
            uid = str(data.get("userId") or "")
            token = data.get("passToken")
            if not uid.isdigit() or not isinstance(token,str) or not token:
                raise LoginError("小米没有返回可用凭据，请重新扫码或使用手动配置")
            self.image = None
            self.message = "手机已确认，正在验证国区健康数据读取权限…"
            self.stage = "verifying"
            return uid, await asyncio.wait_for(validate(uid,token),90)
        raise LoginError("二维码已过期，请重新获取")

    async def execute(self,active):
        import httpx
        async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
            return await self.authorize(client,active)
