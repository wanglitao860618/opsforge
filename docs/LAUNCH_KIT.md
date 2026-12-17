# opsforge 发布与投递物料包（Launch Kit）

> 用途：GitHub 仓库已上线（https://github.com/wanglitao860618/opsforge ），本文件把「投递文案 + 目标清单 + 可复制命令」集中一处，**照抄即可发布**。
> 当前版本：v0.3.0 ｜ 仓库：Public ｜ License：MIT ｜ CI：全绿（3.9 / 3.11 / 3.12 / 3.13）

| 渠道 | 状态 | 谁来做 | 入口 |
|---|---|---|---|
| GitHub Topics（12 个） | ✅ 已打 | 已完成 | — |
| GitHub Release v0.2.0 / v0.3.0 | ✅ 已发 | 已完成 | https://github.com/wanglitao860618/opsforge/releases |
| README 首屏动图 | ✅ 已加（`assets/demo.gif`） | 已完成 | — |
| PyPI 发布 | ⏳ 待你授权 | 你（需 PyPI 账号/令牌） | 见 §4 |
| Show HN | ⏳ 待发 | 你（需 HN 账号） | 见 §1 |
| Reddit / V2EX 等社区 | ⏳ 待发 | 你 | 见 §2 |
| awesome-lists PR | ⏳ 待提 | 你（或给我 token 代提） | 见 §3 |

---

## 1. Show HN（Hacker News）

**提交地址**：https://news.ycombinator.com/submit ，标题填 Title，正文可放 URL 或文本二选一（推荐 Text 贴仓库链接 + 自述，便于置顶首评）。

**Title（≤ 80 字符）**
```
Show HN: opsforge – local-first ops toolbox with 0-100 health score
```

**URL** 填 `https://github.com/wanglitao860618/opsforge`

**Text（若选文本帖，直接复制）**
```
Hi HN,

I run a few small Linux boxes and got tired of logging into each one to eyeball
df/free/uptime before something broke, and of hunting for where a password should
live. So I built opsforge.

It's a zero-build, local-first ops toolbox:
- One CLI for SSH / MySQL / PostgreSQL / Redis / Docker / Kubernetes / Nginx /
  Jenkins / GitLab, every command returns the same JSON envelope (`--json`), so
  scripts and AI agents can consume it.
- `ops inspect` collects disk / memory / load / container status and scores the
  fleet 0-100 with a level (healthy / watch / critical) plus per-finding suggestions.
- A local-only web console (127.0.0.1) renders the same score ring, audit log and
  redacted config view - no frontend build, no database, no agent.
- Credentials stay in `.env` or env vars, are redacted everywhere (logs, audit
  JSONL, API, reports) and never reach argv.
- Dangerous actions need `--force` on CLI or a second confirm (HTTP 409) in the UI.
- For people doing managed ops for clients: `service_ops` keeps one `.env` per
  client, schedules inspects, exports a branded HTML report and pushes alerts to
  WeCom / DingTalk / Lark / generic webhook.

Only third-party dependency is paramiko (SSH), Python 3.9+. MIT.

The demo GIF in the README is a real run against an Ubuntu box: two hosts, score
drops to 45, six findings.

I'd love feedback on the scoring thresholds and on what an ops person would want
next (Windows targets are not supported for inspect yet - it shells out to Linux
commands).

Repo: https://github.com/wanglitao860618/opsforge
```

**首评（发布后立刻以作者身份回帖，可复制）**
```
Author here. A few design notes in case they're useful:

- Scoring is a pure function (core/scoring.py) with thresholds in one dict, so
  you can tune what "healthy" means. High overrides warn, never stacks - avoids
  double-counting the same metric.
- The JSON envelope is fixed: {schema, command, ok, exit_code, data, error, meta}.
  That made the console trivial - it just shells out to the same CLI and renders.
- Secrets: redaction covers env values, Authorization headers and audit records;
  there's a test that asserts no plaintext leaks into /api responses or audit.
- What's NOT there yet: remote Windows targets, a daemon by default (scheduling
  is opt-in via service_ops schedule), and HA. Happy to hear priorities.
```

**注意**：HN 一个项目只发一次 Show HN；选美西时间周二至周四 7-9am PT（北京时间 23 点-次日 1 点）成功率更高；别买票、别刷榜。

---

## 2. 社区帖（英文 / 中文各一版）

### 2.1 Reddit（r/selfhosted、r/devops、r/homelab 选其一，避免跨版重复）

**Title**：`opsforge: one CLI + local web console to inspect and score your Linux boxes (MIT, no agent)`

**Body**
```
Built opsforge over the last few weeks for small self-hosted fleets.

- `ops inspect --json` -> disk / mem / load / docker / k8s per host, scored 0-100
  with findings you can actually act on.
- Local web console on 127.0.0.1:8765 with score ring, audit trail and redacted
  config view. No build step, no DB, no agent to install on targets.
- SSH / MySQL / Postgres / Redis / Docker / K8s / Nginx / Jenkins / GitLab in the
  same unified JSON envelope, so `jq` or an AI agent can drive it.
- Multi-client service workflow (`service_ops`) for people doing managed ops:
  per-client .env, scheduled inspects, branded HTML report, webhook alerts.

Repo + demo GIF: https://github.com/wanglitao860618/opsforge
Only dependency: paramiko. MIT licensed. Feedback welcome.
```

### 2.2 V2EX（`分享创造` 节点）

**标题**：`[分享创造] opsforge：一套 CLI + 本地控制台，给服务器做 0-100 健康分巡检（MIT 开源）`

**正文**
```
因为 GitHub 老是抽风，顺手也搭了个本地裸仓库做备份；主要想说这个项目本身：

opsforge 把 SSH / MySQL / PostgreSQL / Redis / Docker / K8s / Nginx / Jenkins /
GitLab 收进同一套 CLI，所有命令统一输出 JSON envelope（--json），人都能看懂，
脚本和 AI Agent 也能直接吃。

ops inspect 采集磁盘/内存/负载/容器状态，输出 0-100 健康分、等级、逐条处置建议。
本地控制台只绑 127.0.0.1，只读本机 .env，密码在日志、审计、接口、报告里全部打码；
危险操作必须 --force 或页面二次确认（409）。

给做代运维的人还有个 service_ops：一客一 .env、定时巡检、品牌化 HTML 报告、
企业微信/钉钉/飞书 Webhook 告警。

仓库：https://github.com/wanglitao860618/opsforge （README 首屏有跑真实主机的动图）
Python 3.9+，唯一第三方依赖 paramiko，MIT。
```

---

## 3. awesome-lists 投递（提 PR）

**流程**：Fork 目标仓库 → 在 README 对应小节按字母序加一行 → 提交 PR，标题形如 `Add opsforge — local-first ops toolbox with health scoring`，正文贴着仓库链接 + 一句说明 + 已确认 MIT。多数列表要求「有用过/不是空壳」，仓库有 Release、CI、文档、GIF 已满足大部分。

| 目标列表（GitHub） | 找哪个小节 | 建议条目（英文，一行） |
|---|---|---|
| `awesome-selfhosted/awesome-selfhosted` | Software → DevOps / System Administration | `- [opsforge](https://github.com/wanglitao860618/opsforge) - Zero-dependency, local-first automation ops toolbox with SSH, DB, Docker, K8s, CI/CD CLI and 0-100 health scoring. \`MIT\` \`Python\`` |
| `wsvincent/awesome-devops` 等运维清单 | Tools / Monitoring | `- [opsforge](https://github.com/wanglitao860618/opsforge) – local-first ops CLI + console, unified JSON output, health score 0-100, audited & redacted credentials.` |
| `awesome-cli-apps` 类清单 | DevOps | `- [opsforge](https://github.com/wanglitao860618/opsforge) – SSH/DB/Docker/K8s/CI-CD in one Python CLI with JSON envelopes.` |
| `awesome-sysadmin` 类清单 | Monitoring | 同上 |
| `modelcontextprotocol/servers` 等 AI Agent 生态 | Community / Tools | `- [opsforge](...) – local ops toolbox that speaks JSON envelopes; easy to wire as an agent tool (SSH, DB, containers, CI).` |

> 建议先投 1-2 个最匹配的（awesome-selfhosted + 一个 DevOps 清单），PR 语言要英文、简洁，不要同时轰炸。

---

## 4. PyPI 发布

**前置确认（2026-12-17 已查）**：`https://pypi.org/pypi/opsforge/json` 返回 404 → 包名 `opsforge` **可用**。

**方式 A：本地上传（最快，需 PyPI API Token）**
1. 登录 https://pypi.org → Account settings → API tokens → Add API token（scope 选 `Project: opsforge`（首次选 `Entire account`）），复制 `pypi-...` 令牌。
2. 本地执行：
```bash
cd C:/Users/Administrator/WorkBuddy/2026-12-15-12-05-14/opsforge
.venv/Scripts/python.exe -m pip install -q build twine
.venv/Scripts/python.exe -m build                 # 产出 dist/opsforge-0.3.0-py3-none-any.whl 与 .tar.gz
.venv/Scripts/python.exe -m twine check dist/*    # 两行 PASSED
.venv/Scripts/python.exe -m twine upload dist/*   # 提示输入用户名用 __token__，密码粘贴 PyPI 令牌
```
> 令牌只作为一次性输入，不要写进仓库或 `.env`；上传后立刻到 https://pypi.org/project/opsforge/ 验证页面的 README 动图与文件列表。

**方式 B：GitHub Trusted Publisher（推荐长期用，免令牌）**
1. PyPI → Publishing → Add a new pending publisher：Owner `wanglitao860618`、Repository `opsforge`、Workflow `release.yml`、Environment `pypi`。
2. 在 `.github/workflows/release.yml` 增加 job（示例）：
```yaml
  publish-pypi:
    needs: build-and-release
    runs-on: ubuntu-latest
    environment: pypi
    permissions: { id-token: write }
    steps:
      - uses: actions/download-artifact@v4
      - uses: pypa/gh-action-pypi-publish@release/v1
```
（当前 release.yml 用 `softprops/action-gh-release` 直接发，未走 artifact，启用前需补 `actions/upload-artifact` 一步。）

**发布后检查清单**
- [ ] `pip install opsforge` 后 `opsforge-ops --help`、`opsforge-console` 可用（v0.3.0 起 wheel 已含 `opsforge/console/web/` 三个前端文件）
- [ ] PyPI 页面 Project links 指向 GitHub
- [ ] 可选：`pip install opsforge[dev]` 开发依赖正常

---

## 5. 七天发布节奏（建议）

| 天 | 动作 | 产出/指标 |
|---|---|---|
| D0（今天） | 发 v0.3.0 Release（CI 自动构建 whl/tar.gz）；确认 README 动图在手机端也正常 | Release 上线 |
| D1 | Show HN（美西周二-周四早间）；首评跟上 | 观察 HN 首页前 8 小时票数 |
| D2 | V2EX / 即刻 / 小红书技术向各一贴 | 中文反馈 |
| D3 | 提 1 个 awesome-lists PR（awesome-selfhosted） | PR 链接 |
| D4 | PyPI 上传（方式 A） | `pip install opsforge` 可装 |
| D5 | 写一篇项目复盘（架构/评分算法/脱敏设计），发掘金+知乎，回链仓库 | 长尾流量 |
| D6 | 处理 issue、补 README 英文版（若 HN 反馈需要） | 响应记录 |
| D7 | 复盘：star / clone / issue 数；决定 v0.4 方向 | 下一步清单 |

---

## 6. 别做的事

- 不买星、不互刷（GitHub 会清理，且影响账号信誉）。
- 同一内容不在 5 个以上 subreddit 批量贴（会被判定 spam）。
- Show HN 标题不加 "Please upvote"、不用夸张词（"10x", "revolutionary"）。
- awesome-list PR 一次只投 1-2 个，描述保持一行且符合该列表格式。
