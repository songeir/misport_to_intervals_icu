"""One-shot GitHub Actions entry point. Health data stays out of logs."""
import asyncio
import contextlib
import logging
import os
import tempfile
from sync import run


def settings(env):
    def flag(key):
        raw = (env.get(key) or "true").strip().lower()
        if raw not in ("true", "false"):
            raise ValueError(f"{key} must be true or false")
        return raw == "true"

    mode = env.get("MODE") or "sync"
    if mode!="sync":
        raise ValueError("Invalid mode")
    raw = env.get("SYNC_DAYS") or "3"
    if not raw.isdecimal() or len(raw)>2 or not 1 <= int(raw) <= 31:
        raise ValueError("SYNC_DAYS must be 1 to 31")
    cfg = {k: env.get(k,"").strip() for k in ("MI_USER_ID","MI_PASS_TOKEN","INTERVALS_API_KEY")}
    cfg["INTERVALS_KEY"] = cfg.pop("INTERVALS_API_KEY")
    cfg.update(wellness=flag("SYNC_WELLNESS"),
               SYNC_ACTIVITIES=str(flag("SYNC_ACTIVITIES")).lower(),
               SYNC_CYCLING=str(not flag("SKIP_CYCLING")).lower())
    if not cfg["wellness"] and cfg["SYNC_ACTIVITIES"]=="false":
        raise ValueError("Both sync options disabled")
    return int(raw),cfg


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
            with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                await run(days,cfg,"intervals")
                stage = "Mi Fitness / Intervals.icu"
                await run(days,cfg)
        except Exception as exc:
            status = getattr(getattr(exc,"response",None),"status_code","")
            raise SystemExit(f"{stage} failed ({type(exc).__name__} {status}). Check credentials and connectivity.") from None
    print("MiSync completed.")


if __name__=="__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(main())
