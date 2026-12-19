import sqlite3
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from sync import sport, upload, CN


class Tests(unittest.TestCase):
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
