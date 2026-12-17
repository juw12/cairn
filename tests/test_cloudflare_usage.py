import datetime as dt
import os
import tempfile
import unittest
from unittest.mock import patch

from cairn import cloudflare_usage as cf
from cairn.brain import Brain


class CloudflareUsageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Brain(tmp.name)
        self.now = dt.datetime(2026, 12, 17, 23, 45, tzinfo=dt.timezone.utc)
        self.env = {"CAIRN_CF_ACCOUNT_ID": "a" * 32, "CAIRN_CF_READ_TOKEN": "test-only"}
        self.limit = {"plan": "free", "status": "normal", "limit": {"daily": 500000000, "unit": "bytes"}}
        self.usage = {"events": 5, "breakdown": [{"eventSize": 300000000}, {"eventSize": 100000000}]}

    def test_opt_in(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(cf, "get") as request:
            self.assertFalse(cf.sync(self.brain, self.now))
            request.assert_not_called()

    def test_daily_sum_freshness_and_reset(self):
        with patch.dict(os.environ, self.env), patch.object(cf, "get", side_effect=[self.limit, self.usage]) as request:
            self.assertTrue(cf.sync(self.brain, self.now))
            self.assertIn("tz=UTC", request.call_args.args[-1])
            self.assertFalse(cf.sync(self.brain, self.now))
        self.assertNotIn("test-only", self.brain.read(cf.PATH)["text"])
        self.assertEqual(cf.current(self.brain, self.now)["pct"], 80)
        self.assertIsNone(cf.current(self.brain, self.now + dt.timedelta(minutes=15)))

    def test_no_false_zero(self):
        with patch.dict(os.environ, self.env):
            for bad in ({"events": 1, "breakdown": []}, {"events": 7, "breakdown": [{}]}, OSError()):
                with patch.object(cf, "get", side_effect=[self.limit, bad]):
                    self.assertFalse(cf.sync(self.brain, self.now))
                    self.assertIsNone(cf.current(self.brain, self.now))

    def test_event_caps_are_not_bytes(self):
        self.limit.update(status="limited", limit={"daily": 5, "unit": "events"})
        with patch.object(cf, "get", side_effect=[self.limit, self.usage]):
            reading = cf.reading("account", "test-only", self.now)
        self.assertEqual(reading["cf_used"], 5)
        self.assertEqual(reading["cf_status"], "limited")

    def test_windows_setup_checks_before_saving(self):
        from unittest.mock import Mock
        credentials = Mock()
        with patch.dict("sys.modules", win32cred=credentials):
            with patch.object(cf, "get", side_effect=[self.limit, OSError()]):
                with self.assertRaises(OSError):
                    cf.connect_windows(self.brain, "a" * 32, "test-only")
            credentials.CredWrite.assert_not_called()
            self.assertFalse((self.brain.dir / cf.PATH).exists())
            with patch.object(cf, "get", side_effect=[self.limit, self.usage]):
                cf.connect_windows(self.brain, "a" * 32, "test-only")
            credentials.CredWrite.assert_called_once()
            self.assertIsInstance(credentials.CredWrite.call_args.args[0]["CredentialBlob"], str)
            self.assertNotIn("test-only", self.brain.read(cf.PATH)["text"])
            self.assertNotEqual(cf.credential_name(self.brain), cf.credential_name(Brain(self.brain.dir / "other")))
