import unittest
from unittest.mock import patch
from contextlib import nullcontext
from modules import feedback

class ConsentSyncTest(unittest.TestCase):
    def test_sync_and_revoke(self):
        state={"enabled":True,"installation_id":"test"}
        with patch.object(feedback,"locked",return_value=nullcontext()), patch.object(feedback.network_settings,"settings_lock",return_value=nullcontext()), patch.object(feedback,"load",return_value=state), patch.object(feedback,"save"), patch.object(feedback.network_settings,"load_settings",return_value={"online":True,"model":"x4-pro"}) as settings, patch.object(feedback,"post") as post:
            self.assertTrue(feedback.sync_statistics_consent("0.44.4"))
            self.assertTrue(feedback.sync_statistics_consent("0.44.4"))
            self.assertEqual(post.call_count,1)
            state["enabled"]=False
            settings.return_value["online"]=False
            self.assertFalse(feedback.sync_statistics_consent("0.44.4"))
            self.assertEqual(post.call_count,1)
            settings.return_value["online"]=True
            self.assertTrue(feedback.sync_statistics_consent("0.44.4"))
            self.assertFalse(post.call_args.args[1]["consent"])
