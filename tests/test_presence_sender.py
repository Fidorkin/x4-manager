import unittest
from unittest.mock import patch
from contextlib import nullcontext
from modules import feedback

class PresenceSenderTest(unittest.TestCase):
    def test_explicit_consent(self):
        with patch.object(feedback,"locked",return_value=nullcontext()), patch.object(feedback.network_settings,"settings_lock",return_value=nullcontext()), patch.object(feedback,"load") as load, patch.object(feedback,"context",return_value={"model":"x4-plus","version":"0.44.2","consent":True}) as context, patch.object(feedback,"post") as post:
            load.return_value={"enabled":True,"installation_id":"test"}
            self.assertFalse(feedback.send_presence("0.44.2"))
            post.assert_not_called()
            load.return_value["presence_enabled"]=True
            self.assertTrue(feedback.send_presence("0.44.2"))
            post.assert_called_once_with("presence",{"model":"x4-plus","version":"0.44.2","consent":True,"installation_id":"test"})
            context.side_effect=feedback.FeedbackError("offline",403)
            self.assertFalse(feedback.send_presence("0.44.2"))
            self.assertEqual(post.call_count,1)
