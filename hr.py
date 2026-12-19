"""Original Mi Fitness samples and a little-endian FIT activity encoder."""
from struct import pack
from statistics import median

EPOCH = 631065600
SPORT = {"Run": (1,0), "Ride": (2,0), "VirtualRide": (2,6), "Swim": (5,0),
         "Walk": (11,0), "Hike": (17,0), "Fitness": (10,0),
         "WeightTraining": (10,20), "Yoga": (10,43)}


def samples(mi, rows, w):
    first, last = int(w.start_at.timestamp()), int(w.end_at.timestamp())
    values = {}
    for row in rows:
        try:
            t = int(row["time"])
            if not first <= t <= last:
                continue
            hr = int(mi._parse_value(row)["bpm"])
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
        if 1 <= hr <= 254:
            if t in values and values[t] != hr:
                values[t] = None
            else:
                values[t] = hr
    return sorted((t,v) for t,v in values.items() if v)


def describe(points):
    if len(points)<2:
        return "心率点不足，仅摘要"
    gap = median(b[0]-a[0] for a,b in zip(points,points[1:]))
    return f"FIT · 心率 {len(points)} 点 · 中位间隔 {gap:g} 秒"


def crc(data):
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xA001 if value & 1 else 0)
    return value


def fit(w, kind, points):
    start = int(w.start_at.timestamp()) - EPOCH
    end = int(w.end_at.timestamp()) - EPOCH
    elapsed = (end-start)*1000
    buf = bytearray()
    # Redefine local message 0 whenever the global message changes.
    types = {"B":(1,2), "H":(2,132), "I":(4,134), "E":(1,0)}
    def define(number, fields):
        buf.extend(pack("<BBBH B",64,0,0,number,len(fields)))
        for field, t in fields:
            buf.extend(bytes((field,*types[t])))
        fmt = "<B"+"".join(t for _,t in fields).replace("E","B")
        def emit(*values):
            buf.extend(pack(fmt,0,*values))
        return emit

    define(0,[(0,"E"),(1,"H"),(2,"H"),(4,"I")])(4,255,1,start)
    timer = [(253,"I"),(0,"E"),(1,"E")]
    define(21,timer)(start,0,0)
    record = define(20,[(253,"I"),(3,"B")])
    for timestamp,bpm in points:
        record(timestamp-EPOCH,bpm)
    define(21,timer)(end,0,4)
    fields = timer+[(2,"I"),(7,"I"),(8,"I")]
    if w.distance_m and w.distance_m>0:
        fields.append((9,"I"))
    for number,avg_field in [(19,15),(18,16)]:
        meta = [(avg_field,"B")] if w.avg_heart_rate_bpm and 0<w.avg_heart_rate_bpm<255 else []
        args = [end,9 if number==19 else 8,1,start,elapsed,elapsed]
        if len(fields)>6:
            args.append(round(w.distance_m*100))
        if meta:
            args.append(int(w.avg_heart_rate_bpm))
        if number==18:
            meta.extend([(5,"E"),(6,"E"),(25,"H"),(26,"H")])
            args.extend([*SPORT[kind],0,1])
        define(number,fields+meta)(*args)
    define(34,[(253,"I"),(0,"I"),(1,"H"),(2,"E"),(3,"E"),(4,"E")])(end,elapsed,1,0,26,1)
    data = pack("<BBHI4s",12,16,2100,len(buf),b".FIT")+buf
    return data+pack("<H",crc(data))
