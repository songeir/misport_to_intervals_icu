import sqlite3
import unittest
from types import SimpleNamespace
from datetime import datetime,timedelta
from unittest.mock import Mock,AsyncMock
from sync import CN,upload,workout_points
from hr import crc,fit,describe


class HR(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        start = datetime(2025,1,1,23,59,tzinfo=CN)
        self.w = SimpleNamespace(start_at=start,end_at=start+timedelta(seconds=165),
            activity_type="indoor_fitness",distance_m=None,avg_heart_rate_bpm=129)
        self.t = int(start.timestamp())
        self.points = [(self.t+10,120),(self.t+70,138)]
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("create table sent(id text primary key)")
        self.api = Mock()
        self.api.get.return_value.json.return_value=[]

    async def test_midnight(self):
        mi = Mock()
        mi._parse_value=lambda r:r
        mi._fetch_key=AsyncMock(side_effect=[
            [{"time":self.t+i,"bpm":v} for i,v in [(-1,91),(10,120),(10,120),(13,0)]],
            [{"time":self.t+i,"bpm":v} for i,v in [(70,138),(77,122),(77,125),(166,110)]]])
        cache={}
        for _ in range(2):
            self.assertEqual(await workout_points(mi,self.w,cache),self.points)
        self.assertEqual(mi._fetch_key.await_count,2)
        self.assertIn("60 秒",describe(self.points))

    def test_fit(self):
        data=fit(self.w,"Fitness",self.points)
        self.assertEqual(data[8:12],b".FIT")
        self.assertEqual(crc(data),0)
        self.api.post.return_value.json.return_value={"created":[{"id":"x"}]}
        for _ in range(2):
            upload(self.api,self.db,self.w,points=self.points)
        self.api.post.assert_called_once()
        self.assertEqual(self.api.post.call_args.args[0],"activities")
        self.assertEqual(self.api.post.call_args.kwargs["files"]["file"][1],data)

    def test_existing(self):
        self.api.get.return_value.json.return_value=[{"start_date_local":"2025-01-01T23:59:00"}]
        upload(self.api,self.db,self.w,points=self.points)
        self.api.post.assert_not_called()

    def test_error(self):
        self.api.post.return_value.json.return_value={"created":[]}
        with self.assertRaises(ValueError):
            upload(self.api,self.db,self.w,points=self.points)
        self.assertIsNone(self.db.execute("select * from sent").fetchone())
        self.api.post.assert_called_once()

    def test_only_repair_own_empty_manual(self):
        item = dict(id="i111",source="MANUAL",type="Workout",external_id=f"misync-{self.t}",
                    elapsed_time=165,start_date_local="2025-01-01T23:59:00")
        for other in (dict(item,source="STRAVA"),dict(item,stream_types=["heartrate"]),
                      dict(item,elapsed_time=500),dict(item,external_id="another")):
            self.api.get.return_value.json.return_value=[other]
            upload(self.api,self.db,self.w,points=self.points)
        self.api.put.assert_not_called()
        self.api.post.assert_not_called()
        listing=Mock()
        listing.json.return_value=[item]
        detail=Mock()
        detail.raise_for_status.return_value.json.return_value=item
        def streams(data):
            res=Mock()
            res.raise_for_status.return_value.json.return_value=data
            return res
        self.api.get.side_effect=[listing,detail,streams([{"type":"watts"}])]
        upload(self.api,self.db,self.w,points=self.points)
        self.api.put.assert_not_called()
        self.api.get.side_effect=[listing,detail,streams([]),streams([
            {"type":"time","data":[0,10,70,165]},{"type":"heartrate","data":[120,120,138,138]}])]
        upload(self.api,self.db,self.w,points=self.points)
        self.api.put.assert_called_once()
        self.assertEqual(self.api.put.call_args.args[0],"https://intervals.icu/api/v1/activity/i111/streams.csv")
        self.assertEqual(self.api.put.call_args.kwargs["files"]["file"][1],"time,heartrate\n0,\n10,120\n70,138\n165,\n")

    def test_training_file(self):
        import struct
        from workout_hr import decode_training
        raw=struct.pack("<IbBBBBB",self.t,32,5,8,0,255,187)
        def segment(t,hr):
            return struct.pack("<II11x",len(hr),t)+b"".join(bytes((x,0,0,0)) for x in hr)
        raw+=segment(self.t,[0,120,121,255])+segment(self.t+7,[137,138])
        self.assertEqual(decode_training(raw,self.t,32,self.t,self.t+10),
                         [(self.t+1,120),(self.t+2,121),(self.t+7,137),(self.t+8,138)])
        for broken in (raw[:-1],raw+b"x",raw[:5]+bytes([6])+raw[6:]):
            with self.assertRaises(ValueError):
                decode_training(broken,self.t,32,self.t,self.t+10)
