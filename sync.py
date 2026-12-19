"""Personal Mi Fitness CN to Intervals.icu bridge."""
import argparse
import asyncio
import logging
import os
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

CN = timezone(timedelta(hours=8))
SPORTS = {
    "Run": "run running outdoor_running indoor_running treadmill 跑步 户外跑步 室内跑步",
    "Walk": "walk walking outdoor_walking 步行 健走 户外健走",
    "Hike": "hiking hike 徒步 登山",
    "Swim": "swim swimming pool_swimming 游泳 泳池游泳",
    "WeightTraining": "strength_training weight_training 力量训练",
    "Yoga": "yoga 瑜伽",
    "Ride": "ride bike cycling outdoor_cycling 骑行 户外骑行",
    "VirtualRide": "indoor_cycling spinning virtualride 室内骑行 动感单车",
}


def sport(label, cycling=False):
    key = str(label).strip().lower().replace(" ", "_").replace("-", "_")
    for kind, aliases in SPORTS.items():
        if key in aliases.split():
            if kind in ("Ride", "VirtualRide") and not cycling:
                return None
            return kind
    return None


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


def upload(api, db, w, cycling=False):
    kind = sport(w.activity_type, cycling)
    if not kind:
        print("跳过骑行或未知类型", repr(w.activity_type)[:60])
        return
    start = w.start_at.astimezone(CN).replace(tzinfo=None).isoformat(timespec="seconds")
    uid = f"misync-{int(w.start_at.timestamp())}"
    seconds = int((w.end_at - w.start_at).total_seconds())
    if seconds <= 0 or db.execute("SELECT 1 FROM sent WHERE id=?", (uid,)).fetchone():
        return
    if api is None:
        print("预览", kind, start)
        return
    date = start[:10]
    res = api.get("activities", params={"oldest": date, "newest": date})
    res.raise_for_status()
    for a in res.json():
        if a.get("external_id") == uid or (a.get("start_date_local") or "")[:19] == start:
            print("已存在", start)
            return
    body = dict(type=kind, name="Mi Fitness · " + kind, start_date_local=start,
                elapsed_time=seconds, external_id=uid)
    if w.distance_m:
        body["distance"] = w.distance_m
    if w.avg_heart_rate_bpm:
        body["average_heartrate"] = w.avg_heart_rate_bpm
    result = api.post("activities/manual", json=body)
    result.raise_for_status()
    if not result.json().get("id"):
        raise ValueError("Missing activity ID")
    with db:
        db.execute("INSERT INTO sent VALUES (?)", (uid,))
    print("已上传", kind, start)


async def run(days):
    import httpx
    from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter
    today = datetime.now(CN).date()
    start, end = (today - timedelta(days=days-1)).isoformat(), today.isoformat()
    live = os.getenv("DRY_RUN", "true") == "false"
    key = os.getenv("INTERVALS_KEY")
    if live and not key:
        raise ValueError("Missing key")
    mi = MiFitnessCloudAdapter(os.environ["MI_USER_ID"], os.environ["MI_PASS_TOKEN"], region="cn")
    db = sqlite3.connect("/data/state.db")
    db.execute("CREATE TABLE IF NOT EXISTS sent(id TEXT PRIMARY KEY)")
    try:
        if not await mi.connect():
            raise ConnectionError("Mi login")
        with httpx.Client(base_url="https://intervals.icu/api/v1/athlete/0/",
                          auth=("API_KEY", key or ""), timeout=30) as api:
            rows = await collect(mi, start, end)
            print("正式同步" if live else "预览", start, end, "健康记录天数", len(rows))
            if live and rows:
                api.put("wellness-bulk", json=rows).raise_for_status()
            if os.getenv("SYNC_ACTIVITIES") == "true":
                async for w in mi.iter_workouts(start, end):
                    upload(api if live else None, db, w, os.getenv("SYNC_CYCLING") == "true")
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
