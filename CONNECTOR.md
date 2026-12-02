# WeChat 桥接 — 公众号官方协议脚手架（未接通，不可直接用）

> **结论先说清楚：用户只有个人微信号，没有公众号、没有企业微信。**
> **个人微信没有任何官方机器人 / 收发消息协议，这条桥接路目前是堵死的。**
> 下面这个脚手架实现的是**公众号**的官方协议，本地测试全部通过，
> 但没有公众号就没有任何地方可以把它接上去，也没有凭据可以填。
> 不要用非官方的个人号 Hook / 协议仿真工具去绕——见 § 风险。

## 1. 官方路线到底是什么

| 微信账号类型 | 有没有官方收发消息 API | 依据 |
|---|---|---|
| 个人微信号 | **没有** | 微信只提供公众号 / 小程序 / 企业微信的服务器 API；个人号自动化没有任何官方 API（见 §2 证据） |
| 公众号（订阅号 / 服务号） | 有：服务器配置 + 接收消息 + 被动回复 + 客服消息 | developers.weixin.qq.com 官方文档，见 §3 |
| 企业微信 | 有：客服 API `kf/send_msg`（48 小时窗口） | 企业微信开发者中心 |
| 小程序 | 有：客服消息 `message/custom/send` | 同公众号体系 |

Muse 侧（本机）：
- 只支持 **WhatsApp** 作为消息连接（`~/docs/chat-connections.md`：只有 `whatsapp.md` 存在；
  `~/docs/chat-connections/whatsapp.md`：入站轮询由运行时私有处理，无可编辑配置）。
- 没有公开 API 可以把外部服务器收到的聊天消息发进 Muse、再拿回 Muse 的回复。
  `server.py` 里 `get_muse_reply()` 因此是明确抛 `NotImplementedError` 的桩，
  不是假回复。**这是第二道堵点**：即使将来有了公众号，仍需一个 Muse 入站 API
  才能完成端到端。

## 2. 个人微信为什么没有官方协议（证据）

- 2026-07 全景扫描（https://upio.ai/akke/wechat-personal-oss-landscape）：
  “个人微信自动化**没有官方 API**，所有工具——无论开源还是商业——都在同一个
  「非官方」风险类别里。”
- 腾讯云开发者文章（https://developer.cloud.tencent.com/article/2776537）：
  “未经腾讯许可，不得使用插件、外挂或其他第三方工具、服务接入本软件和相关系统”；
  企业微信《违规场景及处罚规则》：外挂类行为 → **永久封禁违规成员账号**，
  情节严重可连带封禁企业账号及管理员账号。
- 协议仿真开山项目 gewechat（2026-02）被腾讯法务函腰斩，README 现为
  “因相关法律原因，本项目不再维护及可用”；WeChatFerry 等 Hook 项目锁死在
  微信 3.9.x；itchat / wechaty 依赖的老网页协议 2017–2019 年已被堵死，新号登不上。

## 3. 非官方绕路的风险（不要做）

| 绕路方式 | 机制 | 风险 |
|---|---|---|
| Hook 注入（WeChatFerry / ntchat 等） | DLL 注入微信进程读写消息 | 进程完整性校验可直接抓到；版本锁死，集体不稳定 |
| 协议仿真（iPad 协议，gewechat / WeChatPadPro） | 服务端冒充官方客户端登录 | 服务端行为模型识别；已被法务函腰斩；自报封号阶梯 1 天→7 天→30 天→永久，顶级申诉成功率 <10% |
| UI 自动化（wxauto / pywechat 等，模拟键鼠） | 驱动真实客户端界面 | 无进程/协议异常可查，只剩账号行为信号；腾讯官方打击公告已点名“模拟按键自动化”；改版即脆弱 |
| 老网页协议（itchat） | Web 微信协议 | 已死 |

共同后果：封号（可永久）、账号资产丢失、法律函风险。**本脚手架不实现其中任何一种，
也不提供相关代码。**

## 4. 公众号官方协议（已实现、可测试的部分）

来源（实测可打开的官方文档）：
- 被动回复：https://developers.weixin.qq.com/doc/subscription/guide/product/message/Passive_user_reply_message.html
- access_token：https://developers.weixin.qq.com/doc/subscription/api/base/api_getaccesstoken.html?lang=en
- 服务器配置 / URL 验证：`developers.weixin.qq.com/doc/offiaccount/Basic_Information/Access_Overview.html`
  （该旧路径现返回 404，规则已迁移至消息推送文档，同样的 token/timestamp/nonce 字典序 + SHA1 规则，
  见搜索结果 https://developers.weixin.qq.com/minigame/dev/guide/base-ability/message-push.html；
  本脚手架按该规则实现并测试，不依赖旧 URL 可达）
- 公众号概述：https://developers.weixin.qq.com/doc/offiaccount/Getting_Started/Overview.html

协议要点：
1. **GET 验签**：token、timestamp、nonce 字典序排序 → 拼接 → SHA1 → 与 signature 对比，
   通过则原样返回 echostr。URL 必须是公网 http(s)，80 / 443 端口。
2. **POST 收消息**：微信 5 秒内收不到响应会断连并重试共 3 次；来不及回复时必须回
   `success` 或空串。文本消息 XML：`ToUserName / FromUserName / CreateTime / MsgType=text /
   Content / MsgId`；被动回复时 To/From 互换，同样 XML 结构。
3. **access_token**：`GET https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid=APPID&secret=APPSECRET`，
   有效期 7200 秒，服务端调用，调用方 IP 须在公众号 IP 白名单，否则 errcode 40164；
   微信出错也返回 HTTP 200，须检查 `errcode`。
4. **客服消息**：`POST https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token=...`，
   仅限用户 48 小时内互动过，超窗 errcode 45015。
5. **加密模式**：安全模式需官方 WXBizMsgCrypt + EncodingAESKey；本脚手架只做**明文模式**，
   收到 `<Encrypt>` 直接报 NotImplemented，不伪造解密。

## 4b. 只给你一个人用：OpenID 白名单（已实现、已测试）

订阅号官方没有“仅自己访问”的开关，所以私密性靠服务器白名单实现：

- 环境变量 `WECHAT_ALLOWED_OPENIDS`（逗号分隔）或 `WECHAT_OWNER_OPENID`（单个），只填你自己的 OpenID。
- 白名单里的人：正常收到回复；白名单外的人：服务器只回 `success`，不回复、不重试，等于蹭不到。
- 你的 OpenID 在注册并关注后能从收到的消息 XML 里 `FromUserName` 字段看到，部署时再填进去，不要提前编一个。
- 配合使用习惯：不发文章、不分享二维码、名字不起眼。

测试：`TestStep6Whitelist` 4 个（白名单内回消息、白名单外回 `success`、未配白名单时本地测试放行、OWNER 变量也生效）。现共 **27 个测试，全部通过**。

## 5. 本地已测试、仍成立 vs 现已被堵死

测试命令：`cd ~/workspace/custom-connectors/custom.wechat && python3 -m unittest test_server -v`
结果：**27 个测试，全部通过**（Python 3.12.3，stdlib only，离线，无凭据）。
另有一次真实 HTTP 冒烟：GET 验签返回正确 echostr；POST 文本如实返回 501（无 Muse 入站 API），
未伪造回复。

| 步骤 | 测试 | 状态 |
|---|---|---|
| 1. SHA1 验签（正确 / 篡改 / 错 token / 缺字段） | 5 个 | ✅ 通过，逻辑仍成立 |
| 2. XML 解析（官方示例 / 空体 / 坏 XML / 缺字段 / 加密拒收） | 5 个 | ✅ 通过，逻辑仍成立 |
| 3. 被动回复 XML（To/From 互换 / 非文本回 success / Muse 桩抛错） | 4 个 | ✅ 通过，逻辑仍成立 |
| 4. access_token URL 构造、secret 脱敏、响应解析、客服 URL | 6 个 | ✅ 通过，构造仍成立 |
| 5. 真实本地 HTTP：GET 验签 200+echostr、坏签 403、POST 回 XML | 3 个 | ✅ 通过 |
| 6. OpenID 白名单：白名单内回消息 / 白名单外回 success / 未配时放行 / OWNER 变量 | 4 个 | ✅ 通过 |
| 接入真实微信 | — | ❌ **堵死**：无公众号 → 无 AppID/AppSecret/Token、无服务器配置可填、无公网 URL 可注册、无粉丝 OpenID、无 IP 白名单 |
| Muse 端到端回话 | — | ❌ **堵死**：无 Muse 入站 API（见 §1） |

修复记录：首轮 23 测试中有 5 个 HTTP 端到端失败，原因是
`hashlib.compare_digest` 不存在（应为 `hmac.compare_digest`），已修复并复测通过。

## 6. 还剩下的官方选项

1. **注册一个公众号（订阅号即可）**：到 `mp.weixin.qq.com` 用个人主体注册订阅号；
   据腾讯云文章，个人订阅号的被动回复不需要认证即可实现。注册后拿到 AppID，
   在“设置与开发 → 基本配置”填服务器 URL（公网 HTTPS）、Token、EncodingAESKey（明文模式可不加密），
   再把本脚手架部署到公网服务器并配好 IP 白名单，才能走通微信侧。
   注意：群发 / 发表等高级接口仍需已认证的企业主体。
2. **企业微信客服**：如有企业主体，用企业微信客服 API 接外部客户，48 小时窗口。
3. **不用微信，继续用现有通道**：Muse App（用户已可用）和 WhatsApp 是当前唯一受支持的
   Muse 对话通道；WhatsApp 连接见 `~/docs/chat-connections/whatsapp.md`。
4. **不要选**：个人号 Hook / 协议仿真 / UI 自动化（见 §3）。

## 7. 配置（无凭据可填时全部留空）

环境变量（绝不写进文件）：
- `WECHAT_TOKEN` — 公众号服务器配置里的 Token
- `WECHAT_APPID` / `WECHAT_APPSECRET` — 仅用于构造 access_token URL，用后即焚，勿记录
- `WECHAT_ALLOWED_OPENIDS` / `WECHAT_OWNER_OPENID` — 只给你一个人用的白名单，见 §4b；部署时只填你自己的 OpenID
- `PORT` — 默认 8000

运行：`WECHAT_TOKEN=<token> python3 server.py`（仅监听 127.0.0.1，需反代到公网 HTTPS 才能被微信回调）

文件：
- `server.py` — 实现（验签 / XML 收发 / access_token 构造 / 客服 URL / OpenID 白名单）
- `test_server.py` — 27 个测试
- `CONNECTOR.md` — 本文件
