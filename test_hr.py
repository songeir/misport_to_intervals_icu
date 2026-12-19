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
