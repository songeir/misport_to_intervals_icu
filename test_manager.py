import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import manager as m


class ManagerTest(unittest.TestCase):
    def test_cycling_guard(self):
        d = dict(m.DEFAULT, sports=["Ride","VirtualRide","Run"])
        c = m.updated(m.DEFAULT,d)
        self.assertEqual(c["sports"],["Run"])
        self.assertEqual(m.arguments(c,"send")["SYNC_CYCLING"],"false")
        d.update(skipCycling=False,sports=["VirtualRide"])
        c = m.updated(m.DEFAULT,d)
        self.assertEqual(m.arguments(c,"preview")["SYNC_CYCLING"],"true")
        self.assertEqual(c["sports"],["VirtualRide"])
        self.assertEqual(m.arguments(dict(c,live=True),"preview")["DRY_RUN"],"true")
        self.assertEqual(m.arguments(c,"send")["DRY_RUN"],"true")

    def test_login(self):
        with TemporaryDirectory() as td:
            p=Path(td)
            with patch.multiple(m,DATA=p,CFG=p/"cfg",BOOT=p/"code",sessions={},failures=[]):
                m.BOOT.write_text("setup")
                a={"code":"setup","password":"fake-test-password"}
                self.assertIn(m.login(a),m.sessions)
                self.assertFalse(m.BOOT.exists())
                with self.assertRaises(ValueError):
                    m.login(dict(a,password="other-test-password"))
                c=m.updated(m.read(),dict(m.DEFAULT,MI_USER_ID="123",MI_PASS_TOKEN="test-secret",INTERVALS_KEY="sample-key"))
                m.write(c)
                self.assertEqual(m.updated(c,m.DEFAULT)["MI_PASS_TOKEN"],"test-secret")
                for k in ["test-secret","sample-key","fake-test-password","hash","salt"]:
                    self.assertNotIn(k,str(m.public(c)))
                self.assertTrue(m.public(c)["mi"])
                with self.assertRaises(ValueError):
                    m.updated(c,dict(m.DEFAULT,clearMi=True,live=True))
