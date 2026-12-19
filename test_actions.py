import unittest
from actions_sync import settings, Summary


class ActionsTests(unittest.TestCase):
    def test_defaults(self):
        days,c = settings({})
        self.assertEqual(days,3)
        self.assertEqual((c["SYNC_CYCLING"],c["SYNC_ACTIVITIES"],c["wellness"]),
                         ("false","true",True))

    def test_live(self):
        days,c = settings(dict(MODE="sync",SYNC_DAYS="31",SKIP_CYCLING="false",
                               SYNC_WELLNESS="false",INTERVALS_API_KEY="dummy"))
        self.assertEqual((days,c["SYNC_CYCLING"],c["wellness"],c["INTERVALS_KEY"]),
                         (31,"true",False,"dummy"))

    def test_reject_invalid(self):
        for opts in (dict(SKIP_CYCLING="off"),dict(SYNC_DAYS="0"),dict(SYNC_DAYS="32"),dict(MODE="other")):
            with self.assertRaises(ValueError):
                settings(opts)

    def test_private_summary(self):
        s=Summary()
        s.write("正式同步 date 健康记录天数 3\n运动 室内健身 date FIT · 心率 74 点\n")
        s.write("date 室内骑行 · 已按设置跳过骑行\n")
        self.assertEqual(s.counts,{"健康记录天数":3,"含心率曲线":1,"已按设置跳过骑行":1})
