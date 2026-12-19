"""MiSync LAN administration. Run sync jobs in isolated child processes."""
import asyncio, hashlib, hmac, ipaddress, json, logging, os, secrets, sqlite3
import ssl, subprocess, sys, threading, time
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from sync import CN, SPORTS, run, export_fit
from miqr import Scan, LoginError

DATA = Path(os.getenv("DATA_DIR", "/data"))
CFG = DATA / "settings.json"
BOOT = DATA / "activation.txt"
KEYS = ("MI_USER_ID", "MI_PASS_TOKEN", "INTERVALS_KEY")
DEFAULT = dict(sports=list(SPORTS)[:-2], skipCycling=True, wellness=True, auto=False, live=False, days=3)
lock = threading.RLock()
sessions = {}
busy = False
due = 0
failures = []
scan = None
last_scan = 0


def active_scan(item):
    with lock:
        return (scan is item and sessions.get(item.owner,0)>time.time()
                and item.stage in ("loading","waiting","verifying"))


def save_account(uid, token):
    cfg = read()
    if cfg.get("MI_USER_ID") and cfg["MI_USER_ID"] != uid:
        raise LoginError("扫码账号与原账号不同，未覆盖。若要换号，请先清除原凭据。")
    cfg.update(MI_USER_ID=uid,MI_PASS_TOKEN=token)
    write(cfg)


def scan_worker(item):
    try:
        uid,token = asyncio.run(item.execute(lambda: active_scan(item)))
        with lock:
            if not active_scan(item):
                return
            save_account(uid,token)
            item.message = "小米已连接，健康数据读取验证通过。"
            item.stage = "done"
    except Exception as exc:
        with lock:
            item.message = str(exc) if isinstance(exc,LoginError) else "登录未完成，请检查 NAS 网络或重新获取二维码。"
            item.stage = "error"
    finally:
        item.image = None


def manage_scan(sid, action, identifier):
    global scan,last_scan
    if action == "start":
        if busy:
            raise ValueError("请等当前任务结束再扫码")
        if scan and scan.owner != sid and active_scan(scan):
            raise ValueError("另一个管理页面正在扫码，请稍后再试")
        if time.monotonic()-last_scan < 3:
            raise ValueError("请稍等几秒再刷新")
        last_scan = time.monotonic()
        scan = Scan(sid)
        threading.Thread(target=scan_worker,args=(scan,),daemon=True).start()
    elif not scan or scan.owner != sid or identifier != scan.id:
        raise ValueError("登录请求已结束，请重新扫码")
    elif action == "cancel":
        scan = None
        return {}
    return scan.status()


def read():
    return json.loads(CFG.read_text("utf8")) if CFG.exists() else dict(DEFAULT)


def write(cfg):
    tmp = CFG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg), encoding="utf8")
    tmp.replace(CFG)


def password(p, salt):
    return hashlib.scrypt(p.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1,
                          maxmem=67108864).hex()


def login(data):
    now = time.time()
    failures[:] = [t for t in failures if now-t < 60]
    if len(failures) >= 8:
        raise ValueError("请稍等一分钟再试")
    cfg = read()
    p = data.get("password", "")
    if "hash" not in cfg:
        if not hmac.compare_digest(BOOT.read_bytes().strip(), data.get("code","").strip().encode()):
            failures.append(now)
            raise ValueError("激活码不正确")
        if len(p) < 12:
            raise ValueError("请设置至少 12 位的管理密码")
        cfg["salt"] = secrets.token_hex(16)
        cfg["hash"] = password(p, cfg["salt"])
        write(cfg)
        BOOT.unlink(missing_ok=True)
    elif not hmac.compare_digest(cfg["hash"], password(p, cfg["salt"])):
        failures.append(now)
        raise ValueError("管理密码不正确")
    failures.clear()
    for key in list(sessions):
        if sessions[key] <= now:
            del sessions[key]
    sid = secrets.token_urlsafe(32)
    sessions[sid] = now + 43200
    return sid


def updated(cfg, data):
    c = dict(cfg)
    for key in KEYS:
        val = data.get(key, "").strip()
        if val:
            if len(val)>4096 or not val.isascii() or not val.isprintable():
                raise ValueError("请检查账号与密钥格式")
            c[key] = val
    if c.get(KEYS[0]) and not c[KEYS[0]].isdigit():
        raise ValueError("小米用户 ID 应为数字")
    if cfg.get(KEYS[0]) and cfg[KEYS[0]] != c.get(KEYS[0]) and not data.get(KEYS[1],"").strip():
        raise ValueError("切换小米账号时需要同时更新 passToken")
    if data.get("clearMi"):
        for k in KEYS[:2]:
            c.pop(k,None)
    if data.get("clearKey"):
        c.pop(KEYS[2],None)
    c["sports"] = [k for k in SPORTS if k in data["sports"]]
    c["skipCycling"] = data.get("skipCycling") is not False
    if c["skipCycling"]:
        c["sports"] = [k for k in c["sports"] if k not in ("Ride","VirtualRide")]
    c["days"] = int(data["days"])
    if not 1 <= c["days"] <= 31:
        raise ValueError("仅支持最近 1 到 31 天")
    for k in ["live","auto","wellness"]:
        c[k] = data.get(k) is True
    if c["live"] and not all(c.get(k) for k in KEYS):
        raise ValueError("正式写入需要完整的两个账号配置")
    if c["auto"] and not all(c.get(k) for k in KEYS[:2]):
        raise ValueError("请先配置小米账号")
    return c


def arguments(c, mode):
    live = mode == "send" and c["live"]
    return dict(c, DRY_RUN="false" if live else "true",
                SYNC_ACTIVITIES="true" if c["sports"] else "false",
                SYNC_CYCLING="true" if not c.get("skipCycling",True) and set(c["sports"]) & {"Ride","VirtualRide"} else "false")


def history(entry=None):
    with closing(sqlite3.connect(DATA / "jobs.db")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS jobs(at TEXT, task TEXT, ok INTEGER, details TEXT)")
        if entry:
            db.execute("INSERT INTO jobs VALUES(?,?,?,?)", entry)
            db.execute("DELETE FROM jobs WHERE rowid NOT IN (SELECT rowid FROM jobs ORDER BY rowid DESC LIMIT 60)")
        return db.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT 60").fetchall()


def worker(c, mode, name):
    global busy
    result, ok = "任务超时或进程异常", False
    try:
        proc = subprocess.run([sys.executable, "-u", "manager.py", "job",mode],
                              input=json.dumps(arguments(c,mode)), text=True, capture_output=True, timeout=900)
        result, ok = proc.stdout.strip()[-5000:], proc.returncode == 0
    except (OSError,subprocess.TimeoutExpired):
        pass
    finally:
        with lock:
            busy = False
            history((datetime.now(CN).strftime("%Y-%m-%d %H:%M:%S"),name,ok,result))


def launch(mode, scheduled=False):
    global busy
    if busy or (scan and active_scan(scan)):
        raise ValueError("已有任务运行中")
    c = read()
    if mode == "send" and not c["live"]:
        raise ValueError("当前为预览模式")
    if mode != "intervals" and not all(c.get(k) for k in KEYS[:2]):
        raise ValueError("请先保存小米用户 ID 和 passToken")
    if mode in ("intervals","send") and not c.get(KEYS[2]):
        raise ValueError("请先保存 Intervals.icu API Key")
    name = {"send":"正式同步","preview":"预览","mi":"小米登录验证","intervals":"Intervals.icu 验证"}[mode]
    busy = True
    threading.Thread(target=worker,args=(c,mode,("定时" if scheduled else "")+name),daemon=True).start()


def schedule():
    global due
    while True:
        with lock:
            c = read()
            if c.get("auto") and not busy and not (scan and active_scan(scan)) and time.time() >= due:
                due = time.time()+3600
                launch("send" if c["live"] else "preview",True)
        time.sleep(10)


def public(c):
    return dict({k:c[k] for k in DEFAULT}, mi=bool(c.get(KEYS[0]) and c.get(KEYS[1])),
                key=bool(c.get(KEYS[2])), busy=busy, logs=history(),
                nextRun=datetime.fromtimestamp(due,CN).strftime("%H:%M") if c["auto"] and due else "")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self,*a):
        pass

    def reply(self, obj, status=200, cookie=None, png=False):
        html = isinstance(obj, bytes)
        raw = obj if html else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "image/png" if png else ("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length",str(len(raw)))
        if cookie is not None:
            self.send_header("Set-Cookie",f"__Host-misync={cookie}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age={43200 if cookie else 0}")
        self.end_headers()
        self.wfile.write(raw)

    def sid(self):
        cookie = SimpleCookie(self.headers.get("Cookie",""))
        return cookie["__Host-misync"].value if "__Host-misync" in cookie else ""

    def do_GET(self):
        if self.path.startswith("/fit/"):
            stamp = self.path[5:]
            with lock:
                if sessions.get(self.sid(),0)<=time.time():
                    return self.reply({},401)
                if not (stamp.isascii() and stamp.isdigit() and len(stamp)==10):
                    return self.reply({},400)
                cfg = read()
            try:
                raw = asyncio.run(asyncio.wait_for(export_fit(cfg,int(stamp)),90))
            except Exception:
                return self.reply({"error":"无法下载，请确认授权和运动选择后重新预览"},422)
            self.send_response(200)
            self.send_header("Content-Type","application/octet-stream")
            self.send_header("Content-Disposition",f'attachment; filename="misync-{stamp}.fit"')
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            return self.wfile.write(raw)
        if self.path.startswith("/qr/"):
            with lock:
                if (scan and active_scan(scan) and self.sid()==scan.owner and scan.image
                        and self.path=="/qr/"+scan.id and time.monotonic()<scan.deadline):
                    return self.reply(scan.image,png=True)
            return self.reply({},404)
        if self.path == "/":
            return self.reply(Path("index.html").read_bytes())
        if self.path != "/state":
            return self.reply({},404)
        with lock:
            c = read()
            if sessions.get(self.sid(),0) <= time.time():
                return self.reply(dict(setup="hash" not in c))
            self.reply(public(c))

    def do_POST(self):
        global due
        if (self.headers.get("Origin") != "https://"+self.headers.get("Host","")
            or self.headers.get("Content-Type") != "application/json"):
            return self.reply({},403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 20000:
                return self.reply({},413)
            d = json.loads(self.rfile.read(size))
            with lock:
                if self.path == "/login":
                    return self.reply({},cookie=login(d))
                if sessions.get(self.sid(),0)<=time.time():
                    return self.reply({"error":"请重新登录"},401)
                if self.path == "/logout":
                    sessions.pop(self.sid(),None)
                    return self.reply({},cookie="")
                if self.path == "/scan":
                    return self.reply(manage_scan(self.sid(), d.get("action"),d.get("id")))
                if self.path == "/save":
                    if busy or (scan and active_scan(scan)):
                        raise ValueError("任务或扫码结束后再保存")
                    before = read()
                    c = updated(before,d)
                    write(c)
                    if c["auto"] != before["auto"]:
                        due = time.time()+3600 if c["auto"] else 0
                elif self.path == "/run":
                    launch(d["mode"])
                else:
                    return self.reply({},404)
            self.reply({})
        except (TypeError,KeyError,AttributeError,ValueError) as e:
            self.reply({"error":str(e) if type(e) is ValueError and not str(e).isascii() else "输入格式错误"},400)


def certificate():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    cert, key = DATA/"server.crt", DATA/"server.key"
    now = datetime.now(timezone.utc)
    ip = ipaddress.ip_address(os.getenv("LAN_IP","127.0.0.1"))
    if cert.exists() and key.exists():
        old = x509.load_pem_x509_certificate(cert.read_bytes())
        if old.not_valid_after_utc > now+timedelta(days=7) and ip in old.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress):
            return cert,key
    private = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"MiSync")])
    crt = (x509.CertificateBuilder().subject_name(n).issuer_name(n).serial_number(x509.random_serial_number())
           .public_key(private.public_key()).not_valid_before(now-timedelta(minutes=5))
           .not_valid_after(now+timedelta(days=365)).add_extension(x509.SubjectAlternativeName(
               [x509.IPAddress(ip),x509.DNSName("localhost")]),critical=False).sign(private,hashes.SHA256()))
    key.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    cert.write_bytes(crt.public_bytes(serialization.Encoding.PEM))
    return cert,key


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    if sys.argv[1:2] == ["job"]:
        c = json.load(sys.stdin)
        try:
            asyncio.run(run(c["days"],c,sys.argv[2]))
        except Exception as e:
            print("任务失败", type(e).__name__,getattr(getattr(e,"response",None),"status_code",""),
                  "请检查小米授权" if isinstance(e,ConnectionError) else "请检查网络和授权")
            sys.exit(1)
        sys.exit()
    DATA.mkdir(parents=True,exist_ok=True)
    if not CFG.exists():
        if not BOOT.exists():
            BOOT.write_text(secrets.token_urlsafe(16))
        print("MiSync 首次激活码（设置管理密码后失效）",BOOT.read_text().strip())
    server = ThreadingHTTPServer(("0.0.0.0",8443),Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*certificate())
    server.socket = ctx.wrap_socket(server.socket,server_side=True,do_handshake_on_connect=False)
    threading.Thread(target=schedule,daemon=True).start()
    print("MiSync HTTPS ready")
    server.serve_forever()
