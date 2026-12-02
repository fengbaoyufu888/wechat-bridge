# WeChat bridge — public deployment (Render free tier)
Account: 㤅麑, AppID wx1f7eb643c9146324. No public server of Yun's own.

## Recommended: Render free
- Free tier: 750 instance-hours/month, 512MB RAM, no card required.
  Source: Render free tier, 750h/month, no card required.
- Downside: sleeps after 15 minutes with no traffic, cold start 30-60s.
  WeChat's server-config verification is a single GET — if the service is
  asleep it can time out. Wake it first by opening the public URL in a
  browser, wait until it responds, then click "Submit" in mp.weixin.qq.com.
  Passive replies have a 5s limit, so a cold start on the first message
  after sleep may also miss — send a second message after waking it.

## Steps
1. Push this folder (`server.py`, `render.yaml`, `Dockerfile`) to a GitHub repo.
2. Render > New Web Service > connect that repo. Build: `true`, Start: `python3 server.py`.
3. In Render > Environment, set (never in a file):
   - `WECHAT_TOKEN` — a token you invent, e.g. a random 16+ char string. Use the
     SAME token in mp.weixin.qq.com server config.
   - `WECHAT_ALLOWED_OPENIDS` — Yun's OpenID only (fill after he follows the
     account and sends a message; the OpenID is the message's FromUserName).
   - `HOST=0.0.0.0` (already in render.yaml).
4. Render gives a public URL like `https://wechat-bridge-xxxx.onrender.com`.
   Open it in a browser first to wake the service.
5. mp.weixin.qq.com > 设置与开发 > 基本配置 > 服务器配置:
   - URL: the Render URL above (https, 443 — Render handles it)
   - Token: the same WECHAT_TOKEN
   - EncodingAESKey: leave / random — this scaffold is 明文模式 only, do NOT
     choose 安全模式 (encrypted mode is not implemented).
   - Message encryption: 明文模式
   - Click Submit. WeChat will GET the URL with signature/timestamp/nonce/
     echostr; the server must return echostr (tested locally, 27 tests pass).
6. IP whitelist (same page): for access_token calls only. Add Render's outbound
   IP if/when customer-service messages are used; passive replies do not need it.

## Alternatives
- Cheap VPS (Alibaba / Tencent Cloud lightweight, ~¥10-30/month, 1核1GB):
  always on, no sleep, but paid and needs setup. Good if Render's sleep is
  annoying.
- ngrok / tunneling: temporary URL, changes on restart — NOT suitable for a
  stable WeChat server URL. Only for a quick test.
- Fly.io: no free tier for new signups (trial credit then pay-as-you-go).

## Still blocked after deployment
Deploying only solves the WeChat side. `get_muse_reply()` in server.py is
still a NotImplementedError stub: Muse has no public inbound API to receive
an external message and return a reply. Until that exists, a message to 㤅麑
will get a 501 from the bridge, not a Muse reply. Do not claim end-to-end
works until that stub is replaced by a real Muse inbound route.
