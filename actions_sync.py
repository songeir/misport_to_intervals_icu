"""One-shot GitHub Actions entry point. Health data stays out of logs."""
import asyncio
import contextlib
import logging
import os
import tempfile
from collections import Counter
from sync import run


def settings(env):
    def flag(key):
        raw = (env.get(key) or "true").strip().lower()
        if raw not in ("true", "false"):
            raise ValueError(f"{key} must be true or false")
        return raw == "true"

    mode = env.get("MODE") or "preview"
    if mode not in ("sync", "preview"):
        raise ValueError("Invalid mode")
    raw = env.get("SYNC_DAYS") or "3"
    if not raw.isdecimal() or len(raw)>2 or not 1 <= int(raw) <= 31:
        raise ValueError("SYNC_DAYS must be 1 to 31")
    cfg = {k: env.get(k,"").strip() for k in ("MI_USER_ID","MI_PASS_TOKEN","INTERVALS_API_KEY")}
    cfg["INTERVALS_KEY"] = cfg.pop("INTERVALS_API_KEY")
    cfg.update(DRY_RUN=str(mode!="sync").lower(), wellness=flag("SYNC_WELLNESS"),
               SYNC_ACTIVITIES=str(flag("SYNC_ACTIVITIES")).lower(),
               SYNC_CYCLING=str(not flag("SKIP_CYCLING")).lower())
    if not cfg["wellness"] and cfg["SYNC_ACTIVITIES"]=="false":
        raise ValueError("Both sync options disabled")
    return int(raw),cfg


class Summary:
    def __init__(self):
        self.counts = Counter()
        self.line = ""

    def write(self, text):
        self.line += text
        while "\n" in self.line:
            row,self.line = self.line.split("\n",1)
            for label in ("健康记录天数","已按设置跳过骑行","未识别","已存在","服务端已去重","已上传","预览","FIT"):
                if label in row:
                    if label=="健康记录天数":
                        self.counts[label] = int(row.split()[-1])
                    else:
                        self.counts[label] += 1
                    break
            if "FIT · 心率" in row:
                self.counts["含心率曲线"] += 1
        return len(text)

    def flush(self):
        pass


async def main():
    try:
        days,cfg = settings(os.environ)
    except ValueError as exc:
        raise SystemExit(str(exc))
    login = os.getenv("MI_LOGIN") or "token"
    if login not in ("password","token"):
        raise SystemExit("MI_LOGIN must be token or password")
    secret = "MI_PASSWORD" if login=="password" else "MI_PASS_TOKEN"
    missing = [k for k in ("MI_USER_ID",secret,"INTERVALS_API_KEY")
               if not os.getenv(k,"").strip()]
    if missing:
        msg = "Missing Actions secrets: " + ", ".join(missing)
        if os.getenv("GITHUB_EVENT_NAME")=="schedule" and len(missing)==3:
            print("::notice::"+msg+"; no sync performed")
            return
        raise SystemExit(msg)
    live = cfg["DRY_RUN"]=="false"
    print("正式同步" if live else "只读预览", days, "天",
          "跳过骑行" if cfg["SYNC_CYCLING"]=="false" else "包含骑行")
    summary = Summary()
    if login=="password":
        from mi_login import password_token,AuthError
        try:
            cfg["MI_PASS_TOKEN"] = await password_token(cfg["MI_USER_ID"],os.environ.pop("MI_PASSWORD"))
        except AuthError as exc:
            raise SystemExit(str(exc)) from None
    stage = "Intervals.icu"
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DATA_DIR"] = tmp
        try:
            with contextlib.redirect_stdout(summary):
                await run(days,cfg,"intervals")
                stage = "Mi Fitness / Intervals.icu"
                await run(days,cfg)
        except Exception as exc:
            status = getattr(getattr(exc,"response",None),"status_code","")
            raise SystemExit(f"{stage} failed ({type(exc).__name__} {status}). Check credentials and connectivity.") from None
    print("完成",dict(summary.counts))


if __name__=="__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main())
