import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
import httpx
import manager as m
from miqr import Scan, LoginError, account_url


def client(timeout=300, result=None):
    def reply(request):
        if request.url.path == "/longPolling/loginUrl":
            assert request.url.params["sid"] == "miothealth"
            body = {"qr":"https://account.xiaomi.com/image","lp":"https://c3.lp.account.xiaomi.com/check","timeout":timeout}
            return httpx.Response(200,text="&&&START&&&"+json.dumps(body))
        if request.url.path == "/image":
            return httpx.Response(200,content=b"\x89PNG\r\n\x1a\nexample")
        return httpx.Response(200,json=result or {"passToken":"sample","userId":123})
    return httpx.AsyncClient(transport=httpx.MockTransport(reply))


class QRTests(unittest.IsolatedAsyncioTestCase):
    async def test_approval(self):
        verifier=AsyncMock(return_value="updated")
        s=Scan("owner")
        async with client() as c:
            self.assertEqual(await s.authorize(c,lambda:True,verifier),("123","updated"))
        verifier.assert_awaited_once_with("123","sample")
        self.assertNotIn("sample",str(s.status()))
        self.assertIsNone(s.image)

    async def test_rejected(self):
        for config in ({"timeout":0},{"result":{"code":4}},{"result":{"userId":123}}):
            async with client(**config) as c:
                with self.assertRaises(LoginError):
                    await Scan("owner").authorize(c,lambda:True)
        for addr in ("http://account.xiaomi.com","https://account.xiaomi.com.example.org","https://127.0.0.1"):
            with self.assertRaises(LoginError):
                account_url(addr)

    def test_preserve(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(m,"CFG",Path(tmp)/"settings.json"):
            m.save_account("123","current")
            with self.assertRaises(LoginError):
                m.save_account("456","different")
            self.assertEqual(m.read()["MI_PASS_TOKEN"],"current")
            s=Scan("a")
            with patch.multiple(m,scan=s,sessions={"a":time.time()+300}):
                with self.assertRaises(ValueError):
                    m.manage_scan("b","cancel",s.id)
                m.manage_scan("a","cancel",s.id)
                with patch.object(s,"execute",AsyncMock(return_value=("123","cancelled"))):
                    m.scan_worker(s)
                self.assertEqual(m.read()["MI_PASS_TOKEN"],"current")
                with patch.object(m,"scan",s),patch.object(s,"execute",AsyncMock(side_effect=LoginError("failed"))):
                    m.scan_worker(s)
                self.assertEqual(m.read()["MI_PASS_TOKEN"],"current")
