import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import app
from modules import feedback as f


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = patch.object(f, "ROOT", Path(self.temp.name))
        self.root.start()
        lock_path = patch.object(f.network_settings, "SETTINGS_FILE", Path(self.temp.name) / "network.json")
        lock_path.start()
        self.addCleanup(lock_path.stop)
        self.addCleanup(self.root.stop)
        self.addCleanup(self.temp.cleanup)
        self.settings = patch.object(f.network_settings, "load_settings", return_value={"online": True, "model": "x4-plus"})
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.post = patch.object(f, "post", return_value={"ok": True})
        self.remote = self.post.start()
        self.addCleanup(self.post.stop)

    def enable(self):
        return f.change({"action": "settings", "enabled": True, "consent": True}, "0.19.0")

    def send(self):
        return f.change({"action": "heartbeat", "consent": True}, "0.19.0")

    def test_default_off_no_identifier(self):
        self.assertFalse(f.public_state()["enabled"])
        self.assertFalse((Path(self.temp.name) / "feedback.json").exists())
        with self.assertRaises(f.FeedbackError):
            self.send()
        self.remote.assert_not_called()

    def test_enable_requires_consent(self):
        with self.assertRaises(f.FeedbackError):
            f.change({"action": "settings", "enabled": True}, "0.19.0")
        self.remote.assert_not_called()

    def test_payload_and_daily_dedup(self):
        self.enable()
        self.assertTrue(self.send()["recorded"])
        self.assertTrue(self.send()["already_sent"])
        self.remote.assert_called_once_with("heartbeat", {"model": "x4-plus", "version": "0.19.0",
            "consent": True, "installation_id": f.load()["installation_id"]})

    def test_disable_blocks(self):
        self.enable()
        f.change({"action": "settings", "enabled": False}, "0.19.0")
        with self.assertRaises(f.FeedbackError):
            self.send()
        self.remote.assert_not_called()

    def test_offline_blocks_both(self):
        self.enable()
        with patch.object(f.network_settings, "load_settings", return_value={"online": False, "model": "x4-plus"}):
            with self.assertRaises(f.FeedbackError):
                self.send()
            with self.assertRaises(f.FeedbackError):
                f.change({"action": "report", "message": "test report", "consent": True}, "0.19.0")
        self.remote.assert_not_called()

    def test_report_independent_and_no_id(self):
        f.change({"action": "report", "message": " test report ", "consent": True}, "0.19.0")
        self.remote.assert_called_once_with("report", {"model": "x4-plus", "version": "0.19.0",
            "consent": True, "message": "test report"})

    def test_report_consent_and_size(self):
        for d in ({"message": "test report"}, {"message": "x", "consent": True},
                  {"message": "x"*2001, "consent": True}):
            with self.assertRaises(f.FeedbackError):
                f.change({"action": "report", **d}, "0.19.0")
        self.remote.assert_not_called()

    def test_not_recorded_is_not_success(self):
        self.enable()
        self.remote.return_value = {"ok": True, "recorded": False}
        self.assertFalse(self.send()["recorded"])
        self.assertIsNone(f.load()["last_day"])

    def test_cross_site(self):
        r = app.test_client().post("/api/feedback", json={},
            headers={"X-X4-Request": "local", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)
        self.remote.assert_not_called()

    def test_network_lock_held_during_send(self):
        import fcntl
        def check_lock(*args):
            with (Path(self.temp.name) / ".network.lock").open("a") as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return {"ok": True}
        self.remote.side_effect = check_lock
        self.enable()
        self.send()
        f.change({"action": "report", "message": "test report", "consent": True}, "0.19.0")
        self.assertEqual(self.remote.call_count, 2)
