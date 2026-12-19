"""Personal Mi Fitness CN to Intervals.icu bridge."""
import argparse
import asyncio
import logging
import os
import re
import sqlite3
import time
from hr import describe, fit, samples
from collections import defaultdict
from datetime import datetime, timedelta, timezone

CN = timezone(timedelta(hours=8))
SPORTS = {
    "Run": "run running outdoor_running outdoor_run indoor_running indoor_run treadmill 跑步 户外跑步 室内跑步 户外跑 室内跑",
    "Walk": "walk walking outdoor_walking outdoor_walk indoor_walking indoor_walk 步行 健走 户外健走 户外步行 室内步行",
    "Hike": "hiking hike outdoor_hiking outdoor_hike 徒步 户外徒步 登山",
    "Swim": "swim swimming pool_swimming open_water_swimming 游泳 泳池游泳 开放水域游泳",
    "WeightTraining": "strength_training weight_training weighttraining 力量训练",
    "Yoga": "yoga 瑜伽",
    "Fitness": "indoor_fitness indoorfitness 室内健身",
    "Ride": "ride bike cycling riding outdoor_cycling outdoor_riding outdoor_ride outdoor_bike road_cycling mountain_biking mountain_bike ebike 骑行 户外骑行 公路骑行 山地骑行",
    "VirtualRide": "indoor_cycling indoor_riding indoor_ride indoor_bike stationary_bike spinning virtualride virtual_ride 室内骑行 动感单车 虚拟骑行",
}
LABELS = dict(Run="跑步",Walk="步行",Hike="徒步",Swim="游泳",WeightTraining="力量训练",
              Yoga="瑜伽",Fitness="室内健身",Ride="户外骑行",VirtualRide="室内或虚拟骑行")
RIDES = {"Ride","VirtualRide"}


def sport(label, cycling=False):
    key = re.sub(r"(?<=[a-z])(?=[A-Z])","_",str(label).strip()).lower()
    key = re.sub(r"[\s-]+","_",key)
    for kind, aliases in SPORTS.items():
        if key in aliases.split():
            if kind in ("Ride", "VirtualRide") and not cycling:
                return None
            return kind
    return None


def safe_type(value):
    if not isinstance(value,(int,str)) or isinstance(value,bool):
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    if not re.fullmatch(r"[a-zA-Z0-9_ .\-\u4e00-\u9fff]{1,48}",raw) or re.search(r"\d{9}",raw):
        return "已隐藏"
    return raw


def resolve_type(item, payload):
    fields = {"key":item.get("key"),"sport_type":payload.get("sport_type"),
              "sportType":payload.get("sportType"),"category":item.get("category")}
    tags = {k:safe_type(v) for k,v in fields.items() if safe_type(v)}
    matches = [sport(t,True) for t in tags.values()]
    known = [k for k in matches if k]
    detail = " ".join(f"{k}={v}" for k,v in tags.items()) or "类型字段为空"
    if not known:
        return None, detail
    # A conflict must never let a ride through as another activity.
    if any(k in RIDES for k in known) and not all(k in RIDES for k in known):
        return None, "字段冲突 "+detail
    if any(re.search(r"cycl|bike|riding|ride|骑行|单车",v,re.I) and not sport(v,True)
           for v in tags.values()):
        return None, "骑行类型待确认 "+detail
    return known[0], detail


class SportFields:
    """Keep all three upstream type fields before the adapter flattens them."""
    async def _fetch_sport_records_by_time(self,*args,**kwargs):
        items = await super()._fetch_sport_records_by_time(*args,**kwargs)
        result = []
        for item in items:
            kind,detail = resolve_type(item,self._parse_value(item))
            result.append(dict(item,category="indoor_fitness" if kind=="Fitness" else kind or detail))
        return result


def day(dt):
    return dt.astimezone(CN).date().isoformat()


async def collect(mi, start, end):
    days = defaultdict(dict)
    async for d in mi.iter_daily_activity(start, end):
        if d.steps > 0:
            days[d.date]["steps"] = d.steps
    async for s in mi.iter_sleep_sessions(start, end):
        if s.is_nap or not s.time_asleep_minutes:
            continue
        row = days[day(s.end_at)]
        seconds = s.time_asleep_minutes * 60
        if seconds > row.get("sleepSecs", 0):
            row["sleepSecs"] = seconds
            row.pop("sleepScore", None)
            if s.sleep_score:
                row["sleepScore"] = s.sleep_score
    latest = {}
    async for h in mi.iter_heart_rate(start, end):
        k = day(h.timestamp)
        if h.sample_type == "resting" and h.bpm and (k not in latest or h.timestamp > latest[k]):
            latest[k] = h.timestamp
            days[k]["restingHR"] = h.bpm
    return [dict(id=k, **v) for k, v in days.items() if start <= k <= end]


def upload(api, db, w, cycling=False, allowed=None, points=()):
    kind = sport(w.activity_type, True)
    stamp = w.start_at.astimezone(CN).strftime("%m-%d %H:%M") if hasattr(w,"start_at") else ""
    if not kind:
        print(stamp,"未识别，未上传 ·",str(w.activity_type)[:180])
        return
    if kind in RIDES and not cycling:
        print(stamp,LABELS[kind],"· 已按设置跳过骑行")
        return
    if allowed is not None and kind not in allowed:
        print(stamp,LABELS[kind],"· 未勾选此项目，请在「同步内容」中选择")
        return
    start = w.start_at.astimezone(CN).replace(tzinfo=None).isoformat(timespec="seconds")
    uid = f"misync-{int(w.start_at.timestamp())}"
    seconds = int((w.end_at - w.start_at).total_seconds())
    if seconds <= 0:
        return
    sent = db.execute("SELECT 1 FROM sent WHERE id=?", (uid,)).fetchone()
    if api is None:
        print("预览", LABELS[kind], start, describe(points), "已同步" if sent else "",
              uid if len(points)>=2 else "")
        return
    if sent:
        return
    date = start[:10]
    res = api.get("activities", params={"oldest": date, "newest": date})
    res.raise_for_status()
    for a in res.json():
        if a.get("external_id") == uid or (a.get("start_date_local") or "")[:19] == start:
            print("已存在", start)
            return
    body = dict(type="Workout" if kind=="Fitness" else kind, name="Mi Fitness · " + LABELS[kind], start_date_local=start,
                elapsed_time=seconds, external_id=uid)
    if w.distance_m:
        body["distance"] = w.distance_m
    if w.avg_heart_rate_bpm:
        body["average_heartrate"] = w.avg_heart_rate_bpm
    if len(points)>=2:
        result = api.post("activities",params={"name":body["name"],"external_id":uid},
                          files={"file":(uid+".fit",fit(w,kind,points),"application/octet-stream")})
    else:
        result = api.post("activities/manual", json=body)
    result.raise_for_status()
    reply = result.json()
    if not isinstance(reply,dict) or not (reply.get("id") or reply.get("created") or reply.get("duplicates")):
        raise ValueError("Missing activity ID")
    with db:
        db.execute("INSERT INTO sent VALUES (?)", (uid,))
    print("服务端已去重" if reply.get("duplicates") else "已上传", LABELS[kind], start, describe(points))


async def workout_points(mi,w,cache):
    rows = []
    date = w.start_at.astimezone(CN).date()
    last = w.end_at.astimezone(CN).date()
    if (last-date).days > 31:
        raise ValueError("Invalid workout duration")
    while date <= last:
        key = date.isoformat()
        if key not in cache:
            cache[key] = await mi._fetch_key("heart_rate",key,key)
        rows.extend(cache[key])
        date += timedelta(days=1)
    return samples(mi,rows,w)


async def export_fit(cfg,ts):
    from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
    class Client(SportFields,MiFitnessCloudAdapter):
        pass
    mi = Client(cfg["MI_USER_ID"],cfg["MI_PASS_TOKEN"],region="cn")
    date = datetime.fromtimestamp(ts,CN).date().isoformat()
    try:
        if not await mi.connect():
            raise ConnectionError()
        async for w in mi.iter_workouts(date,date):
            kind = sport(w.activity_type,not cfg.get("skipCycling",True))
            if kind and kind in cfg["sports"] and int(w.start_at.timestamp())==ts:
                points = await workout_points(mi,w,{})
                if len(points)>=2:
                    return fit(w,kind,points)
        raise ValueError("No matching workout")
    finally:
        await mi.close()


async def run(days, settings=None, check=""):
    import httpx
    from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
    today = datetime.now(CN).date()
    start, end = (today - timedelta(days=days-1)).isoformat(), today.isoformat()
    cfg = os.environ if settings is None else settings
    live = cfg.get("DRY_RUN", "true") == "false"
    key = cfg.get("INTERVALS_KEY")
    if check == "intervals":
        with httpx.Client(auth=("API_KEY", key), timeout=20) as client:
            client.get("https://intervals.icu/api/v1/athlete/0/wellness",
                       params={"oldest": end, "newest": end}).raise_for_status()
        print("Intervals.icu 读取验证通过")
        return
    if live and not key:
        raise ValueError("Missing key")
    class Client(SportFields,MiFitnessCloudAdapter):
        pass
    mi = Client(cfg["MI_USER_ID"], cfg["MI_PASS_TOKEN"], region="cn")
    db = sqlite3.connect(os.path.join(os.getenv("DATA_DIR", "/data"), "state.db"))
    db.execute("CREATE TABLE IF NOT EXISTS sent(id TEXT PRIMARY KEY)")
    try:
        if not await mi.connect():
            raise ConnectionError("Mi login")
        if check == "mi":
            print("小米账号登录验证通过")
            return
        with httpx.Client(base_url="https://intervals.icu/api/v1/athlete/0/",
                          auth=("API_KEY", key or ""), timeout=30) as api:
            rows = await collect(mi, start, end) if cfg.get("wellness", True) else []
            print("正式同步" if live else "预览", start, end, "健康记录天数", len(rows))
            if live and rows:
                api.put("wellness-bulk", json=rows).raise_for_status()
            if cfg.get("SYNC_ACTIVITIES") == "true":
                cache = {}
                cycling = cfg.get("SYNC_CYCLING") == "true"
                async for w in mi.iter_workouts(start, end):
                    kind = sport(w.activity_type,cycling)
                    points = ()
                    if kind and kind in cfg.get("sports",SPORTS):
                        uid = f"misync-{int(w.start_at.timestamp())}"
                        if live and db.execute("SELECT 1 FROM sent WHERE id=?", (uid,)).fetchone():
                            continue
                        points = await workout_points(mi,w,cache)
                    upload(api if live else None, db, w, cycling, cfg.get("sports"),points)
    finally:
        db.close()
        await mi.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--days", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.days <= 31:
        parser.error("days must be 1..31")
    while True:
        try:
            asyncio.run(run(args.days))
        except Exception as exc:
            print("同步失败", type(exc).__name__, getattr(getattr(exc, "response", None), "status_code", ""))
            if args.once:
                raise SystemExit(1)
        if args.once:
            break
        time.sleep(3600)
