"""Tests for the WeChat Official Account scaffold — one test per protocol step.

Run:  python3 -m unittest test_server -v
All tests are offline, stdlib only, no credentials, no network to WeChat.
Step 1: GET signature verification (official SHA1 rule)
Step 2: POST XML parsing (official inbound text example)
Step 3: Passive text-reply XML generation (official outbound format)
Step 4: access_token URL construction + response parsing (no live call)
Step 5: HTTP end-to-end via a real local server (GET verify + POST reply)
Step 6: Failure paths — bad signature, malformed XML, encrypted payload,
        non-text message (must return "success", not retry-loop)
"""
import hashlib
import os
import threading
import unittest
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET

import server

TOKEN = "test_token_123"
TIMESTAMP = "1714036504"
NONCE = "1514711492"

INBOUND_TEXT_XML = """<xml>
<ToUserName><![CDATA[gh_official]]></ToUserName>
<FromUserName><![CDATA[o_fan_openid]]></FromUserName>
<CreateTime>1460537339</CreateTime>
<MsgType><![CDATA[text]]></MsgType>
<Content><![CDATA[欢迎开启公众号开发者模式]]></Content>
<MsgId>6272960105994287618</MsgId>
</xml>"""


def _expected_sig(token, ts, nonce):
    return hashlib.sha1("".join(sorted([token, ts, nonce])).encode()).hexdigest()


class TestStep1Signature(unittest.TestCase):
    def test_compute_matches_official_rule(self):
        self.assertEqual(server.compute_signature(TOKEN, TIMESTAMP, NONCE),
                         _expected_sig(TOKEN, TIMESTAMP, NONCE))

    def test_verify_accepts_correct_signature(self):
        sig = _expected_sig(TOKEN, TIMESTAMP, NONCE)
        self.assertTrue(server.verify_signature(TOKEN, sig, TIMESTAMP, NONCE))

    def test_verify_rejects_tampered_signature(self):
        self.assertFalse(server.verify_signature(TOKEN, "0" * 40, TIMESTAMP, NONCE))

    def test_verify_rejects_wrong_token(self):
        sig = _expected_sig(TOKEN, TIMESTAMP, NONCE)
        self.assertFalse(server.verify_signature("wrong_token", sig, TIMESTAMP, NONCE))

    def test_verify_rejects_missing_fields(self):
        self.assertFalse(server.verify_signature(TOKEN, "", TIMESTAMP, NONCE))
        self.assertFalse(server.verify_signature("", "x", TIMESTAMP, NONCE))


class TestStep2ParseXml(unittest.TestCase):
    def test_parse_official_inbound_text_example(self):
        msg = server.parse_inbound_xml(INBOUND_TEXT_XML)
        self.assertEqual(msg["ToUserName"], "gh_official")
        self.assertEqual(msg["FromUserName"], "o_fan_openid")
        self.assertEqual(msg["CreateTime"], "1460537339")
        self.assertEqual(msg["MsgType"], "text")
        self.assertEqual(msg["Content"], "欢迎开启公众号开发者模式")
        self.assertEqual(msg["MsgId"], "6272960105994287618")

    def test_parse_rejects_empty_body(self):
        with self.assertRaises(ValueError):
            server.parse_inbound_xml("")

    def test_parse_rejects_malformed_xml(self):
        with self.assertRaises(ET.ParseError):
            server.parse_inbound_xml("<xml><unclosed>")

    def test_parse_rejects_missing_required_field(self):
        with self.assertRaises(ValueError):
            server.parse_inbound_xml("<xml><ToUserName><![CDATA[x]]></ToUserName></xml>")

    def test_parse_rejects_encrypted_payload(self):
        with self.assertRaises(NotImplementedError):
            server.parse_inbound_xml(
                "<xml><ToUserName><![CDATA[x]]></ToUserName>"
                "<FromUserName><![CDATA[y]]></FromUserName>"
                "<MsgType><![CDATA[text]]></MsgType>"
                "<Encrypt><![CDATA[abc]]></Encrypt></xml>")


class TestStep3ReplyXml(unittest.TestCase):
    def test_reply_swaps_to_from_and_keeps_content(self):
        xml = server.build_text_reply_xml("o_fan_openid", "gh_official", "你好",
                                          create_time=12345678)
        root = ET.fromstring(xml)
        got = {c.tag: (c.text or "") for c in root}
        self.assertEqual(got["ToUserName"], "o_fan_openid")
        self.assertEqual(got["FromUserName"], "gh_official")
        self.assertEqual(got["CreateTime"], "12345678")
        self.assertEqual(got["MsgType"], "text")
        self.assertEqual(got["Content"], "你好")

    def test_handle_post_text_returns_reply_xml(self):
        # Muse reply is the known blocker: patch only for the WeChat-side test.
        orig = server.get_muse_reply
        server.get_muse_reply = lambda text, openid: f"[test echo] {text}"
        try:
            reply = server.handle_post(INBOUND_TEXT_XML)
        finally:
            server.get_muse_reply = orig
        root = ET.fromstring(reply)
        got = {c.tag: (c.text or "") for c in root}
        self.assertEqual(got["ToUserName"], "o_fan_openid")
        self.assertIn("欢迎开启公众号开发者模式", got["Content"])

    def test_handle_post_non_text_returns_success(self):
        xml = INBOUND_TEXT_XML.replace(
            "<MsgType><![CDATA[text]]></MsgType>",
            "<MsgType><![CDATA[image]]></MsgType>")
        self.assertEqual(server.handle_post(xml), "success")

    def test_get_muse_reply_is_explicit_blocker(self):
        with self.assertRaises(NotImplementedError):
            server.get_muse_reply("hi", "o_fan_openid")


class TestStep6Whitelist(unittest.TestCase):
    """Only Yun's OpenID gets a reply; everyone else gets 'success' (no reply)."""

    def setUp(self):
        self._orig_env = (os.environ.get("WECHAT_ALLOWED_OPENIDS"),
                          os.environ.get("WECHAT_OWNER_OPENID"))
        self._orig_reply = server.get_muse_reply
        server.get_muse_reply = lambda text, openid: f"[test echo] {text}"

    def tearDown(self):
        server.get_muse_reply = self._orig_reply
        for key, val in zip(("WECHAT_ALLOWED_OPENIDS", "WECHAT_OWNER_OPENID"),
                            self._orig_env):
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val

    def test_no_whitelist_allows_all_for_testing(self):
        os.environ.pop("WECHAT_ALLOWED_OPENIDS", None)
        os.environ.pop("WECHAT_OWNER_OPENID", None)
        self.assertTrue(server.is_allowed_openid("o_fan_openid"))
        self.assertIn("欢迎开启公众号开发者模式", server.handle_post(INBOUND_TEXT_XML))

    def test_whitelisted_openid_gets_reply(self):
        os.environ["WECHAT_ALLOWED_OPENIDS"] = "o_fan_openid"
        self.assertTrue(server.is_allowed_openid("o_fan_openid"))
        reply = server.handle_post(INBOUND_TEXT_XML)
        self.assertIn("欢迎开启公众号开发者模式", reply)

    def test_non_whitelisted_openid_gets_success_no_reply(self):
        os.environ["WECHAT_ALLOWED_OPENIDS"] = "o_yun_only"
        self.assertFalse(server.is_allowed_openid("o_fan_openid"))
        self.assertEqual(server.handle_post(INBOUND_TEXT_XML), "success")

    def test_owner_env_var_also_whitelists(self):
        os.environ.pop("WECHAT_ALLOWED_OPENIDS", None)
        os.environ["WECHAT_OWNER_OPENID"] = "o_fan_openid"
        self.assertTrue(server.is_allowed_openid("o_fan_openid"))
        self.assertFalse(server.is_allowed_openid("o_stranger"))


class TestStep4AccessToken(unittest.TestCase):
    def test_build_url_has_official_host_path_and_params(self):
        url = server.build_access_token_url("wxAPPID", "SECRET_X")
        self.assertTrue(url.startswith(
            "https://api.weixin.qq.com/cgi-bin/token?"))
        self.assertIn("grant_type=client_credential", url)
        self.assertIn("appid=wxAPPID", url)
        self.assertIn("secret=SECRET_X", url)

    def test_build_url_requires_both_credentials(self):
        with self.assertRaises(ValueError):
            server.build_access_token_url("", "SECRET_X")
        with self.assertRaises(ValueError):
            server.build_access_token_url("wxAPPID", "")

    def test_redact_url_hides_secret(self):
        url = server.build_access_token_url("wxAPPID", "SECRET_X")
        self.assertNotIn("SECRET_X", server.redact_url(url))
        self.assertIn("appid=wxAPPID", server.redact_url(url))

    def test_parse_access_token_response_ok(self):
        self.assertEqual(
            server.parse_access_token_response(
                {"access_token": "tok123", "expires_in": 7200}), "tok123")

    def test_parse_access_token_response_error_is_surfaced(self):
        # WeChat returns HTTP 200 even on error — errcode must be checked.
        with self.assertRaises(ValueError):
            server.parse_access_token_response(
                {"errcode": 40013, "errmsg": "invalid appid"})

    def test_custom_send_url(self):
        self.assertEqual(
            server.build_custom_send_url("tok123"),
            "https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token=tok123")


class TestStep5HttpEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        server.WeChatHandler.token = TOKEN
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.WeChatHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        # Patch Muse reply for the HTTP POST test only.
        cls._orig = server.get_muse_reply
        server.get_muse_reply = lambda text, openid: f"[test echo] {text}"

    @classmethod
    def tearDownClass(cls):
        server.get_muse_reply = cls._orig
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def test_get_verification_returns_echostr(self):
        sig = _expected_sig(TOKEN, TIMESTAMP, NONCE)
        echostr = "4375120948345356249"
        with urllib.request.urlopen(
                self._url(f"/wechat?signature={sig}&timestamp={TIMESTAMP}"
                          f"&nonce={NONCE}&echostr={echostr}")) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read().decode(), echostr)

    def test_get_verification_rejects_bad_signature(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(
                self._url("/wechat?signature=bad&timestamp=1&nonce=2&echostr=x"))
        self.assertEqual(cm.exception.code, 403)

    def test_post_text_returns_reply_xml(self):
        req = urllib.request.Request(
            self._url("/wechat"), data=INBOUND_TEXT_XML.encode(),
            headers={"Content-Type": "application/xml"}, method="POST")
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            root = ET.fromstring(resp.read().decode())
            got = {c.tag: (c.text or "") for c in root}
            self.assertEqual(got["ToUserName"], "o_fan_openid")
            self.assertEqual(got["MsgType"], "text")


if __name__ == "__main__":
    unittest.main()
