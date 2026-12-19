import unittest
import asyncio
import contextlib
import io
import os
import sys
from unittest.mock import patch
from actions_sync import settings, main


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

    def test_private_output(self):
        async def fake(*args):
            print("private activity 123")
            print("private samples", file=sys.stderr)

        output = io.StringIO()
        env = dict(MI_PASS_TOKEN="example", MI_USER_ID="123", INTERVALS_API_KEY="dummy")
        with patch.dict(os.environ, env, clear=True), patch("actions_sync.run", fake):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                asyncio.run(main())
        self.assertEqual(output.getvalue().strip(), "MiSync completed.")

    def test_private_error(self):
        async def fail(*args):
            raise RuntimeError("private error details")

        env = dict(MI_PASS_TOKEN="example", MI_USER_ID="123", INTERVALS_API_KEY="dummy")
        with patch.dict(os.environ, env, clear=True), patch("actions_sync.run", fail):
            with self.assertRaises(SystemExit) as error:
                asyncio.run(main())
        self.assertNotIn("private", str(error.exception))
        self.assertIn("RuntimeError", str(error.exception))
