"""Public Actions diagnostics. Never render exception strings, URLs or payloads."""
import json
import re
import traceback
from pathlib import Path
import httpx


class LoginResponseError(Exception):
    def __init__(self, reason, code):
        self.reason = reason
        self.code = code if re.fullmatch(r"-?[0-9]{1,7}", str(code)) else None


async def inspect_login(response):
    # Observe the existing request without making an extra login attempt.
    if (response.url.host != "account.xiaomi.com" or
            response.url.path != "/pass/serviceLogin" or response.status_code != 200):
        return
    await response.aread()
    body = json.loads(response.text.lstrip().removeprefix("&&&START&&&"))
    code = body.get("code")
    if body.get("notificationUrl") or body.get("captchaUrl"):
        raise LoginResponseError("小米要求交互验证，请在官网完成验证", code)
    if code not in (None, 0, "0"):
        raise LoginResponseError("小米拒绝登录，请核对账号和令牌是否配对", code)
    missing = [k for k in ("passToken", "userId", "ssecurity", "location") if k not in body]
    if missing:
        raise LoginResponseError("小米登录响应缺少 " + ", ".join(missing), code)


class LoginDiagnostics:
    # The upstream connect() catches exceptions and only returns False.
    connect_failure = None

    async def _login_with_token(self, user_id, pass_token):
        hooks = self._client.event_hooks["response"]
        hooks.append(inspect_login)
        try:
            await super()._login_with_token(user_id, pass_token)
        except Exception as exc:
            self.connect_failure = ("小米账号登录", exc)
            raise
        finally:
            hooks.remove(inspect_login)

    async def _discover_data_types(self):
        try:
            return await super()._discover_data_types()
        except Exception as exc:
            self.connect_failure = ("小米数据类型查询", exc)
            raise


def diagnose(stage, exc):
    while isinstance(exc, RuntimeError) and exc.__cause__ is not None:
        exc = exc.__cause__
    status = getattr(getattr(exc, "response", None), "status_code", None)
    hint = "请按代码位置检查接口或处理逻辑"
    if isinstance(exc, LoginResponseError):
        hint = exc.reason
        if exc.code is not None:
            hint += f" (Xiaomi code={exc.code})"
    elif isinstance(exc, httpx.TimeoutException):
        hint = "请求超时，请稍后重试"
    elif isinstance(exc, httpx.NetworkError):
        hint = "网络连接失败，请稍后重试"
    elif isinstance(exc, json.JSONDecodeError):
        hint = "服务端未返回预期的 JSON"
    elif isinstance(exc, httpx.HTTPStatusError):
        hint = "请求失败"
        if status in (401, 403):
            hint = "认证或权限失败，请核对对应服务的授权"
        elif status == 429 or status >= 500:
            hint = "限流或服务暂时不可用，请稍后重试"
    elif type(exc).__name__ == "MiFitnessAuthenticationError":
        hint = "小米健康服务认证失败，请核对小米授权"
    elif isinstance(exc, RuntimeError) and "pagination" in str(exc):
        hint = "小米接口分页异常"
    frames = [f for f in traceback.extract_tb(exc.__traceback__)
              if Path(f.filename).name in {"sync.py","actions_sync.py","mi_fitness_cloud.py",
                                           "hr.py","workout_hr.py","diagnostics.py"}]
    where = ""
    if frames:
        f = frames[-1]
        where = f" · {Path(f.filename).name}:{f.lineno} {f.name}"
    http = f" HTTP {status}" if isinstance(status, int) else ""
    return f"{stage} · {type(exc).__name__}{http} · {hint}{where}"
