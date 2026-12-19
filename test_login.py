import unittest
from unittest.mock import AsyncMock
import httpx
from mi_login import exchange,AuthError


class LoginTests(unittest.IsolatedAsyncioTestCase):
    def client(self,body):
        client=AsyncMock()
        def reply(data):
            return httpx.Response(200,json=data,request=httpx.Request("GET","https://account.xiaomi.com"))
        client.get.return_value=reply(dict(callback="https://sts-hlth.io.mi.com/healthapp/sts",
                                            qs="q",_sign="s",sid="miothealth"))
        client.post.return_value=reply(body)
        return client

    async def test_success(self):
        c=self.client(dict(code=0,userId=123,passToken="example-token"))
        self.assertEqual(await exchange(c,"123","example-password"),"example-token")
        c.post.assert_awaited_once()
        self.assertNotIn("example-password",str(c.post.call_args))

    async def test_challenge(self):
        for result in (dict(code=0,notificationUrl="private"),dict(code=87001),
                       dict(code=0,userId=124,passToken="private"),
                       dict(code=0,userId=123),dict(code=70016,description="private")):
            c=self.client(result)
            with self.assertRaises(AuthError) as error:
                await exchange(c,"123","example-password")
            self.assertNotIn("private",str(error.exception))
            c.post.assert_awaited_once()
