# ft42-tg-bot — 42.space 预测市场 Telegram 告警机器人

> 🌐 **中文** · [English](./README.md)

一个自托管的 Telegram 机器人，实时监控 [42.space](https://www.42.space) 预测市场：**尾盘预警 / 新盘上线 / 大额交易**，自动推送到你的 Telegram，并支持用户在群里自助订阅。基于 Clawby 聚合 API（`ft42_*` 接口族），**FastAPI 单进程 + SQLite**，无需额外数据库服务。

---

## ✨ 功能

| 功能 | 说明 |
|---|---|
| ⏳ 尾盘预警 | 距最后下注 ≤N 分钟（默认 16）且总市值达阈值 → 推送全部赔率、判定标准、资金池、成交量、总市值 |
| 🆕 新盘上线 | 新预测开盘即推送（首轮启动静默入库，不刷屏） |
| 🐋 大额交易 | 成交量差分门控，单笔 ≥$X（默认 500）的大额买卖 → 推送 |
| 🔧 管理台 | `/admin` 网页（Basic Auth）实时改所有阈值、看运行状态 / API 额度 / 最近告警、一键测试推送 |
| 🌏 中文翻译 | *(可选)* 把英文判定标准翻译成中文（任意 OpenAI 兼容接口；不配置则显示英文原文） |
| 🎟️ 邀请页脚 | *(可选)* 每条消息末尾自动附带社区邀请链接 |

> 用户在 Telegram 给 bot 发 `/start` 即可自助订阅、`/stop` 退订，无需管理员操作。

---

## 🚀 快速开始（本地运行）

### 1. 前置要求
- **Python 3.10+**
- 一个 **Telegram Bot Token**（下面教你拿）
- 一个 **Clawby API Key**（`ft42_*` 数据源，来自 [openclawby.com](https://www.openclawby.com)）

### 2. 创建 Telegram Bot
1. 在 Telegram 找 [@BotFather](https://t.me/BotFather)，发送 `/newbot`，按提示拿到 **bot token**（形如 `123456:ABC-DEF...`）。
2. 给你新建的 bot 发任意一条消息（或把它拉进群再发一条）——这样它才能读到 chat id。

### 3. 安装依赖
```bash
cd 42space_tg_bot
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### 4. 配置
```bash
cp .env.example .env
```
编辑 `.env`，至少填好 `CLAWBY_API_KEY`、`TG_BOT_TOKEN`、`ADMIN_PASSWORD`。全部变量见下方「配置（.env）」一节。

### 5. 获取 TG_CHAT_ID（可选但推荐）
```bash
TG_BOT_TOKEN=你的token python3 get_chat_id.py
```
它会列出候选 chat id，把要推送的填进 `.env` 的 `TG_CHAT_ID`（多个用逗号分隔）。
> 也可以留空——之后直接在 Telegram 给 bot 发 `/start` 自助订阅即可。

### 6. 启动
```bash
set -a; source .env; set +a
./.venv/bin/uvicorn app.main:app --port 8642
```
- 管理台：<http://127.0.0.1:8642/admin>（用户名 `admin`，密码 = 你设的 `ADMIN_PASSWORD`）
- 在 Telegram 给 bot 发 `/start` → 收到欢迎语即订阅成功，此后自动收告警。

---

## 🔧 配置（.env）

| 变量 | 必填 | 说明 |
|---|:---:|---|
| `CLAWBY_API_KEY` | ✅ | Clawby 聚合 API key（`ft42_*` 数据源）。免费额度约 20 次/分钟。 |
| `TG_BOT_TOKEN` | ✅ | @BotFather 给的 bot token。 |
| `TG_CHAT_ID` | ➖ | 默认推送目标 chat id，逗号分隔。留空则完全靠 `/start` 自助订阅。 |
| `ADMIN_PASSWORD` | ✅ | `/admin` 管理台密码（用户名固定 `admin`）。**务必修改**。 |
| `SUB2API_BASE`<br>`SUB2API_KEY`<br>`SUB2API_MODEL` | ➖ | 中文翻译用的 **OpenAI 兼容**接口。填你自己的中转、或任意官方大模型（OpenAI 等）的 base url / api key / 模型名。**留空则跳过翻译**，直接显示英文判定标准。 |
| `CDC_INVITE_URL`<br>`CDC_INVITE_TEXT` | ➖ | 每条消息末尾的邀请页脚。`CDC_INVITE_URL` 置空即关闭。 |
| `SCAN_INTERVAL` / `RELAY_MIN_GAP` / `ACTIVITY_BUDGET` / `MARKET_LOCALE` / `TZ_OFFSET_HOURS` / … | ➖ | 扫描频率、限流、时区等调优项，默认值见 `.env.example`。 |

> ⚠️ **`.env` 会被 systemd 的 `EnvironmentFile` 加载，不支持行内 `#` 注释**；含空格的值要用双引号（如 `CDC_INVITE_TEXT="🎟️ 加入 CDC 社区"`）。照 `.env.example` 的格式填即可。

---

## 🖥️ 部署到服务器（生产环境，systemd 常驻）

准备一台 Linux 服务器（Ubuntu 等），用自带的 `deploy.sh` 一键部署：**rsync 上传 → 建 venv 装依赖 → 安装并启动 systemd 服务**。

### 一键部署
在**本地**项目目录执行：
```bash
DEPLOY_HOST=ubuntu@你的服务器IP \
DEPLOY_KEY=~/.ssh/你的私钥.pem \
./deploy.sh
```
支持的环境变量：
- **`DEPLOY_HOST`**（必填）：`user@host`，如 `ubuntu@1.2.3.4`
- `DEPLOY_KEY`：SSH 私钥路径（默认 `~/.ssh/id_rsa`），也可作为第一个参数：`./deploy.sh ~/.ssh/mykey.pem`
- `DEPLOY_DEST`：远程安装目录（默认 `/home/ubuntu/ft42-tg-bot`）

首次部署时脚本会从 `.env.example` 生成远程 `.env` 并提示你去填：
```bash
ssh -i ~/.ssh/你的私钥.pem ubuntu@你的服务器IP
nano /home/ubuntu/ft42-tg-bot/.env      # 填好各项 key
sudo systemctl restart ft42bot
```
> 若你改了 `DEPLOY_DEST`、或远程用户不是 `ubuntu`，请同步修改 `ft42bot.service` 里的 `WorkingDirectory` / `ExecStart` / `EnvironmentFile` 路径。

### 服务管理
```bash
sudo systemctl status ft42bot      # 查看状态
sudo systemctl restart ft42bot     # 重启
journalctl -u ft42bot -f           # 实时日志
```

### 手动部署（不用 deploy.sh）
1. 把项目拷到服务器，例如 `/home/ubuntu/ft42-tg-bot`
2. `python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt`
3. `cp .env.example .env` 并填好各项
4. `sudo cp ft42bot.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now ft42bot`

> 🔒 **安全提示**：管理台默认监听 `0.0.0.0:8642`。若要公网访问，请在防火墙/安全组只放行你自己的 IP，并**强烈建议**放到 nginx + HTTPS 之后；或干脆不开公网，用 SSH 隧道访问：`ssh -L 8642:localhost:8642 user@你的服务器`，然后本地开 <http://localhost:8642/admin>。

---

## 🧠 工作原理

- 每 `SCAN_INTERVAL` 秒一轮：**1 次 `ft42_markets`**（三个检测器共享该快照）+ **≤`ACTIVITY_BUDGET` 次 `ft42_activity`**（只查成交量有变化的市场）。
- 全局 `RELAY_MIN_GAP`（默认 3.2s）节流，稳守免费额度 20 次/分钟。
- 去重：尾盘每市场一次、新盘 first-seen、交易按 txHash 幂等；**重启不会重复告警**（状态存 SQLite）。
- 告警推送与自助订阅回复都会在末尾自动附上邀请页脚（可关闭）。

### 告警口径假设（如与 42.space 页面不符，改 `scanner.py`）
- **Pool**（资金池）= Σ(outcome.payout × mintedQuantity)，合约抵押池估算；**Total MCap** = API 的 `totalMarketCap`
- **赔率 %** = 该选项 price ÷ 所有选项 price 之和（归一化）
- 市场链接格式 `https://www.42.space/event/{合约地址}`，可用 `MARKET_URL_TMPL` 覆盖
- 交易类型：默认排除 `FINALISE,CLAIM`，其余只要 `collateral ≥ X` 就告警（管理台可改）

### 💰 成本提示
Clawby 免费额度约 20 次/分钟，按调用计费。默认参数下基线约 **1500–3000 次/天**（视市场活跃度）。若告警量大，建议给你的 key 配更高档位，或调大 `SCAN_INTERVAL` / 调小 `ACTIVITY_BUDGET`。

---

## 🩺 故障排查

| 现象 | 排查 |
|---|---|
| **启动后迟迟没告警** | 多半正常——首轮会把已有市场静默入库、不推送；且只有满足阈值（尾盘倒计时 / 市值 / 交易额）的市场才触发。用管理台「测试推送」或 `curl http://127.0.0.1:8642/health`（看 `last_cycle_ts` / `live_markets`）确认扫描与链路正常。 |
| **完全收不到消息** | ① 确认已在 Telegram 给 bot 发过 `/start`（自助订阅），或 `.env` 的 `TG_CHAT_ID` 填对；② `journalctl -u ft42bot -f` 看发送日志；③ 核对 `TG_BOT_TOKEN`。 |
| **判定标准是英文** | 没配 `SUB2API_*`，属正常。填入任意 OpenAI 兼容接口的 base / key / model 即可翻译成中文。 |
| **日志报 429 / 限流** | 免费额度 20 次/分钟。调大 `RELAY_MIN_GAP`（拉长调用间隔）或调小 `ACTIVITY_BUDGET`。 |
| **管理台打不开** | 确认端口 `8642` 已放行（或走 SSH 隧道）、用户名是 `admin`、密码为 `.env` 里的 `ADMIN_PASSWORD`。 |
| **改了配置不生效** | 阈值类在管理台保存即热生效；改**代码或 `.env`** 需 `sudo systemctl restart ft42bot`。 |

---

## 📁 项目结构
```
app/
  main.py        FastAPI 入口：管理台 + 设置 API + 后台扫描任务
  scanner.py     核心扫描循环、三个检测器、告警渲染
  clawby.py      Clawby relay 客户端（限流 + 重试）
  tg.py          Telegram 发送（HTML、自动分块、多订阅者）
  responder.py   处理 /start /stop /help 自助订阅
  analysis.py    盘口分析（赔率、技术指标等）
  translate.py   英文判定标准 → 中文（可选 LLM）+ 繁转简
  db.py          SQLite 状态与去重
  config.py      环境变量与默认设置
  admin.html     管理台页面
get_chat_id.py   辅助脚本：发现 chat id
deploy.sh        一键部署到服务器
ft42bot.service  systemd 单元文件
requirements.txt 依赖
```

---

## ⚠️ 免责声明
本项目仅用于信息聚合与提醒，**不构成任何投资建议**。预测市场有风险，请自行判断决策。
