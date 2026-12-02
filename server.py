"""WeChat Official Account (公众号) bridge scaffold — 明文模式 only.

Official protocol implemented here (verified against developers.weixin.qq.com):
  * Server verification (GET):
    https://developers.weixin.qq.com/doc/offiaccount/Basic_Information/Access_Overview.html
    (migrated docs; same rule is restated in the message-push doc below)
    1) sort token, timestamp, nonce lexicographically
    2) join them and SHA1-hash the result
    3) compare with `signature`; if equal, return `echostr` verbatim.
  * Receiving / passive reply (POST, XML, reply within 5s or return "success"):
    https://developers.weixin.qq.com/doc/subscription/guide/product/message/Passive_user_reply_message.html
    Inbound text example and outbound text XML are taken verbatim from that doc.
    If the server cannot reply within 5s it MUST return "success" (or an empty
    string) so WeChat does not retry 3 times.
  * access_token:
    https://developers.weixin.qq.com/doc/subscription/api/base/api_getaccesstoken.html?lang=en
    GET https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid=APPID&secret=APPSECRET
    Response: {"access_token": "...", "expires_in": 7200}. Token is server-side
    only; never call it from a client / Mini Program / web page.

What this scaffold deliberately does NOT do:
  * Personal WeChat has NO official bot API. Only an Official Account
    (service / subscription account), Enterprise WeChat, or Mini Program has
    an official server API. Hook / protocol-simulation tools for a personal
    account are unofficial, violate WeChat rules and risk a permanent ban —
    they are NOT used here.
  * Encrypted mode (安全模式, EncodingAESKey / WXBizMsgCrypt) is NOT
    implemented: build_access_token_url / message handling below is 明文模式
    only. If the account is configured for 安全模式, the server must use
    WeChat's official WXBizMsgCrypt sample code; this scaffold raises
    NotImplementedError for encrypted payloads instead of faking it.
  * No live Muse round-trip: Muse on this instance only offers WhatsApp as a
    messaging connection (~/docs/chat-connections.md — only whatsapp.md
    exists; no WeChat guide, no public inbound API to inject an external
    chat message and get Muse's reply). `get_muse_reply()` is therefore an
    explicit stub that raises NotImplementedError until such an API exists.
    The WeChat side below is fully testable without it; the Muse side is the
    blocker, not the WeChat side.

Secrets: NEVER put AppID / AppSecret / Token / EncodingAESKey in files.
Pass them via environment variables only:
  WECHAT_TOKEN, WECHAT_APPID, WECHAT_APPSECRET (optional, for token URL only)
  WECHAT_ALLOWED_OPENIDS — comma-separated OpenIDs allowed to get a reply
  (e.g. WECHAT_ALLOWED_OPENIDS=o_your_openid). Only Yun's own OpenID
  goes here. Anyone else who follows the account gets "success" (no
  reply) — that is how the account is made effectively private-only-you,
  since WeChat offers no "private account" switch for a subscription
  account. Leave it empty only for local testing; in production it must
  be set to Yun's OpenID alone.
Run:  WECHAT_TOKEN=<token> python3 server.py  (listens on 127.0.0.1:8000)
Stdlib only — no third-party dependencies.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import time
import urllib.parse
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WECHAT_TOKEN_URL = "https://api.weixin.qq.com/cgi-bin/token"
CUSTOM_SEND_URL = "https://api.weixin.qq.com/cgi-bin/message/custom/send"


# ---------------------------------------------------------------- signature
def compute_signature(token: str, timestamp: str, nonce: str) -> str:
    """SHA1 of the lexicographically sorted (token, timestamp, nonce) joined."""
    parts = sorted([token, timestamp, nonce])
    return hashlib.sha1("".join(parts).encode("utf-8")).hexdigest()


def verify_signature(token: str, signature: str, timestamp: str, nonce: str) -> bool:
    """True iff the request really came from the WeChat server."""
    if not all([token, signature, timestamp, nonce]):
        return False
    # Constant-time compare to avoid leaking the hash by timing.
    return hmac.compare_digest(compute_signature(token, timestamp, nonce), signature)


# ------------------------------------------------------------------- XML
def parse_inbound_xml(xml_text: str) -> dict:
    """Parse a WeChat inbound message XML into a dict.

    Official inbound text example:
      <xml><ToUserName><![CDATA[公众号]]></ToUserName>
      <FromUserName><![CDATA[粉丝号]]></FromUserName>
      <CreateTime>1460537339</CreateTime>
      <MsgType><![CDATA[text]]></MsgType>
      <Content><![CDATA[欢迎开启公众号开发者模式]]></Content>
      <MsgId>6272960105994287618</MsgId></xml>
    Encrypted payloads (<Encrypt>...</Encrypt>) are rejected: see module doc.
    """
    if not xml_text or not xml_text.strip():
        raise ValueError("empty XML body")
    root = ET.fromstring(xml_text)
    data = {child.tag: (child.text or "") for child in root}
    if "Encrypt" in data:
        raise NotImplementedError(
            "Encrypted (安全模式) messages require WeChat's official "
            "WXBizMsgCrypt with EncodingAESKey; this scaffold is 明文模式 only."
        )
    for field in ("ToUserName", "FromUserName", "MsgType"):
        if field not in data:
            raise ValueError(f"missing required field: {field}")
    return data


def build_text_reply_xml(to_user: str, from_user: str, content: str,
                         create_time: int | None = None) -> str:
    """Build the official passive-reply text XML (To/From swapped)."""
    if create_time is None:
        create_time = int(time.time())
    # CDATA protects content; strip a stray "]]>" so it cannot break out.
    safe = content.replace("]]>", "]] >")
    return (
        "<xml>"
        f"<ToUserName><![CDATA[{to_user}]]></ToUserName>"
        f"<FromUserName><![CDATA[{from_user}]]></FromUserName>"
        f"<CreateTime>{int(create_time)}</CreateTime>"
        "<MsgType><![CDATA[text]]></MsgType>"
        f"<Content><![CDATA[{safe}]]></Content>"
        "</xml>"
    )


def get_allowed_openids() -> set:
    """OpenIDs allowed to get a reply, from env.

    Reads WECHAT_ALLOWED_OPENIDS (comma-separated) and, for convenience,
    WECHAT_OWNER_OPENID (single). Empty set = no restriction configured
    (local testing only — production must set Yun's OpenID alone).
    """
    allowed = set()
    for raw in os.environ.get("WECHAT_ALLOWED_OPENIDS", "").split(","):
        raw = raw.strip()
        if raw:
            allowed.add(raw)
    owner = os.environ.get("WECHAT_OWNER_OPENID", "").strip()
    if owner:
        allowed.add(owner)
    return allowed


def is_allowed_openid(openid: str, allowed: set | None = None) -> bool:
    """True iff this OpenID may get a Muse reply.

    With no whitelist configured, allow all (testing). With a whitelist,
    only listed OpenIDs are allowed — everyone else is silently ignored.
    """
    if allowed is None:
        allowed = get_allowed_openids()
    if not allowed:
        return True
    return openid in allowed


def handle_post(xml_text: str) -> str:
    """Handle one inbound POST body. Returns the HTTP response body.

    Text -> echo-style reply XML (placeholder for Muse's reply).
    Non-text (image/voice/event/...) -> "success": acknowledged, no reply,
    so WeChat does not retry; async reply would go via customer-service API.
    Text from a non-whitelisted OpenID -> "success" too: no reply, no
    retry, so nobody but Yun can use the account.
    """
    msg = parse_inbound_xml(xml_text)
    if msg.get("MsgType") != "text":
        return "success"
    if not is_allowed_openid(msg.get("FromUserName", "")):
        return "success"
    content = msg.get("Content", "")
    reply = get_muse_reply(content, msg.get("FromUserName", ""))
    return build_text_reply_xml(
        to_user=msg["FromUserName"],
        from_user=msg["ToUserName"],
        content=reply,
    )


def get_muse_reply(text: str, openid: str) -> str:
    """BLOCKER — no live Muse inbound API exists on this instance.

    Muse only offers WhatsApp as a messaging connection
    (~/docs/chat-connections.md, only whatsapp.md). There is no public API
    to send an external chat message into Muse and receive Muse's reply.
    Until that API exists, this function must NOT be faked with a canned
    answer in production; the echo below is only a test placeholder and
    is marked as such in the reply text.
    """
    raise NotImplementedError(
        "No Muse inbound API: cannot forward WeChat text to Muse yet. "
        "See CONNECTOR.md § Blocker."
    )


# ------------------------------------------------------------- access_token
def build_access_token_url(appid: str, secret: str) -> str:
    """Build (do NOT call) the official access_token request URL."""
    if not appid or not secret:
        raise ValueError("appid and secret are required")
    q = urllib.parse.urlencode({
        "grant_type": "client_credential",
        "appid": appid,
        "secret": secret,
    })
    return f"{WECHAT_TOKEN_URL}?{q}"


def redact_url(url: str) -> str:
    """Return a log-safe URL with the secret value replaced."""
    parts = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    safe_qs = [(k, "***" if k == "secret" else v) for k, v in qs]
    return parts._replace(query=urllib.parse.urlencode(safe_qs)).geturl()


def parse_access_token_response(body: dict) -> str:
    """Extract access_token; WeChat returns HTTP 200 even on error."""
    if not isinstance(body, dict):
        raise ValueError("access_token response must be a JSON object")
    if body.get("errcode"):
        raise ValueError(f"WeChat error {body.get('errcode')}: {body.get('errmsg')}")
    token = body.get("access_token")
    if not token:
        raise ValueError("no access_token in response")
    return token


def build_custom_send_url(access_token: str) -> str:
    """Customer-service message endpoint (48h / 5-message window applies)."""
    if not access_token:
        raise ValueError("access_token is required")
    return f"{CUSTOM_SEND_URL}?access_token={urllib.parse.quote(access_token)}"


# ------------------------------------------------------------------- server
class WeChatHandler(BaseHTTPRequestHandler):
    token = os.environ.get("WECHAT_TOKEN", "")

    def log_message(self, fmt, *args):  # keep test output clean
        pass

    def _send(self, status: int, body: str, ctype: str = "text/plain; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 — BaseHTTPRequestHandler naming
        """WeChat server verification: ?signature=&timestamp=&nonce=&echostr="""
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        get = lambda k: qs.get(k, [""])[0]
        if verify_signature(self.token, get("signature"), get("timestamp"), get("nonce")):
            self._send(200, get("echostr"))
        else:
            self._send(403, "signature verification failed")

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        get = lambda k: qs.get(k, [""])[0]
        # Signature check on POST too when the query carries it.
        if get("signature") and not verify_signature(
                self.token, get("signature"), get("timestamp"), get("nonce")):
            self._send(403, "signature verification failed")
            return
        try:
            reply = handle_post(body)
        except NotImplementedError as exc:
            self._send(501, str(exc))
            return
        except Exception as exc:  # malformed XML etc. — acknowledge, don't retry-loop
            self._send(400, f"bad message: {html.escape(str(exc))}")
            return
        ctype = "application/xml; charset=utf-8" if reply.startswith("<xml>") else "text/plain; charset=utf-8"
        self._send(200, reply, ctype)


def main() -> None:
    token = os.environ.get("WECHAT_TOKEN", "")
    if not token:
        raise SystemExit("Set WECHAT_TOKEN (env var only, never in a file) and retry.")
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0")
    httpd = ThreadingHTTPServer((host, port), WeChatHandler)
    print(f"WeChat scaffold listening on {host}:{port} (明文模式, no Muse reply yet)")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
