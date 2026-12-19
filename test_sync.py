import sqlite3
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from sync import sport, upload, CN, resolve_type, SportFields
from unittest.mock import AsyncMock,patch


class Tests(unittest.TestCase):
    def test_types(self):
        for key,expected in [("outdoor_riding","Ride"),("indoor_riding","VirtualRide"),
                             ("outdoorHiking","Hike"),("outdoor_running","Run"),
                             ("strength_training","WeightTraining")]:
            kind,_=resolve_type({"category":"sport","key":key},{})
            self.assertEqual(sport(kind,True),expected)
        self.assertEqual(resolve_type({"category":3,"key":"sport"},{"sport_type":"pool_swimming"})[0],"Swim")
        self.assertIsNone(resolve_type({"category":"running","key":"indoor_riding"},{})[0])
        self.assertEqual(resolve_type({"key":42,"category":"sport"},{}),(None,"key=42 category=sport"))

    def test_diagnostics(self):
        with patch("builtins.print") as log:
            upload(None,None,SimpleNamespace(activity_type="indoor_riding"))
            self.assertIn("按设置跳过骑行",str(log.call_args))
            upload(None,None,SimpleNamespace(activity_type="key=42 category=sport"))
            self.assertIn("key=42",str(log.call_args))

    def test_mi_fitness_and_riding(self):
        kind,_=resolve_type({"key":"indoor_fitness","category":"indoor_fitness"},{"sport_type":399})
        self.assertEqual(kind,"Fitness")
        self.assertEqual(resolve_type({"key":"indoor_riding","category":"indoor_riding"},{"sport_type":7})[0],"VirtualRide")
        self.assertIsNone(sport("workout",True))
        self.assertIsNone(sport("399",True))
        start=datetime.now(CN)
        w=SimpleNamespace(activity_type="indoor_fitness",start_at=start,end_at=start+timedelta(minutes=10),
                          distance_m=None,avg_heart_rate_bpm=120)
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE sent(id TEXT PRIMARY KEY)")
        api=Mock()
        api.get.return_value.json.return_value=[]
        api.post.return_value.json.return_value={"id":"a"}
        upload(api,db,w,False,["WeightTraining"])
        api.post.assert_not_called()
        upload(api,db,w,False,["Fitness"])
        self.assertEqual(api.post.call_args.kwargs["json"]["type"],"Workout")
        db.close()

    def test_skip(self):
        api = Mock()
        for label in ["骑行", "室内骑行", "动感单车", "Ride", "VirtualRide", "outdoor cycling",
                      "mountain_bike", "ebike", "cycling", "42", None, "workout", "run_bike"]:
            upload(api, None, SimpleNamespace(activity_type=label))
        self.assertFalse(api.mock_calls)

    def test_switch(self):
        self.assertEqual(sport("cycling", True), "Ride")
        self.assertEqual(sport("indoor cycling", True), "VirtualRide")
        self.assertIsNone(sport("42", True))

    def test_repeat(self):
        start = datetime.now(CN)
        w = SimpleNamespace(activity_type="running", start_at=start, end_at=start+timedelta(hours=1),
                            distance_m=8000, avg_heart_rate_bpm=140)
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE sent(id TEXT PRIMARY KEY)")
        api = Mock()
        api.get.return_value.json.return_value = []
        api.post.return_value.json.return_value = {"id": "i1"}
        upload(None, db, w)
        upload(api, db, w)
        upload(api, db, w)
        api.post.assert_called_once()
        db.close()


class AdapterTest(unittest.IsolatedAsyncioTestCase):
    async def test_raw_fields(self):
        class Base:
            _fetch_sport_records_by_time=AsyncMock(return_value=[
                {"key":"indoor_riding","category":"cycling"},
                {"key":"workout","category":"fitness","value":{"sport_type":"running"}},
                {"key":"badminton","category":"ball"}])
            def _parse_value(self,item):
                return item.get("value",{})
        class Client(SportFields,Base):
            pass
        rows=await Client()._fetch_sport_records_by_time("x","y")
        self.assertEqual([row["category"] for row in rows],["VirtualRide","Run","key=badminton category=ball"])
