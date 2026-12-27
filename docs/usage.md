# 使用指南

本文按「装好 → 跑通 → 改成自己的」顺序介绍 NewsRadar 的日常用法。配置字段逐项说明见 [configuration.md](configuration.md)，流程与部署见 [workflow.md](workflow.md)。

## 1. 环境要求与安装

- Python 3.10 及以上
- 唯一第三方依赖：`requests`

```bash
git clone https://github.com/hyun103/newsradar.git
cd newsradar
pip install -r requirements.txt
```

也可以以包的方式安装，之后可直接使用 `newsradar` 命令（下文统一写 `python -m newsradar`，两种等价）：

```bash
pip install -e .
newsradar --version
```

## 2. 五分钟上手

```bash
# ① 用预设生成 config.json（35 个公开 RSS 源 + 7 个板块 + 涉华观察名单）
python -m newsradar init

# ② 抓取 + 打分 + 去重 + 观察名单 + 历史召回 → 写入 data/
python -m newsradar prepare

# ③ 编辑：三选一
#    A. 不用 LLM，直接机械成稿
python -m newsradar run --mechanical
#    B. API 模式（先改 config.json：editor.mode = "api"，设置 NEWSRADAR_API_KEY）
python -m newsradar editor
#    C. Agent 模式：把 prompts/editor.md 交给任意 AI Agent，让它读 data/ 写出 news.json

# ④ 发布（Agent 模式写完 JSON 后执行）
python -m newsradar publish data/<YYYYMMDD>news.json
```

成功后 `data/` 下会多出：

```
data/
├─ latest.json              候选池（约 80 条）
├─ brief.txt                候选池纯文本
├─ watch.json               观察名单命中
├─ history_hits.json        历史召回命中
├─ health_YYYYMMDD.json     逐源失败与去重统计
├─ YYYYMMDDnews.json        当日结构化简报
├─ YYYYMMDDnewsradar.html   单文件 HTML（双击即看）
└─ YYYYMMDDnewsradar.txt    纯文本版
```

同样内容会归档到 `archive/YYYY-MM-DD/`（`config.publish.archive` 可关）。

## 3. 改成自己的

### 3.1 加源 / 停源

编辑 `config.json` 的 `feeds`：

```jsonc
{
  "name": "Example Tech",
  "url": "https://example.com/feed.xml",
  "section": "tech",
  "region": "全球",
  "country": "国际",
  "authority": 0.8,
  "enabled": true
}
```

停用某个源只把 `enabled` 改成 `false`。改完跑 `python -m newsradar prepare`，在 `data/health_<ymd>.json` 的 `failures[]` 里确认没有它。

### 3.2 加/改板块

`config.sections` 数组的顺序就是版面顺序，每个板块：

```jsonc
{ "key": "ai", "name": "AI 前沿", "nav": "AI", "emoji": "🤖",
  "color": "#45d6b0", "paper_color": "#155e52", "numbered": false }
```

然后把相关源的 `section` 改成 `"ai"`。不需要改 Python 代码，渲染、校验、TXT 版都会跟着变。

### 3.3 中国大陆网络：走代理

```jsonc
"proxy": {
  "url": "http://127.0.0.1:1080",
  "direct_domains": ["kyivpost.com", "oilprice.com"]
}
```

- `url` 留空则全部直连；命中 `direct_domains` 的域名直连。
- 也可以不改配置，用环境变量：`NEWSRADAR_PROXY=http://127.0.0.1:1080 python -m newsradar prepare`。
- 某些源证书异常时可设 `"http": {"verify_tls": false}`。

### 3.4 换版面主题

- `config.render.theme`：`paper`（复古报纸，默认）或 `dark`（深色情报简报）。
- 单次覆盖：`python -m newsradar render data/x.json --theme dark`。
- `branding.title / subtitle / doc_title / tagline` 可改报头与页脚文案。

💡 完整效果见 [`examples/sample-output.html`](../examples/sample-output.html)：

![样例输出](assets/screenshot.png)

## 4. 每日工作流详解

### 4.1 prepare 做了什么

| 步骤 | 说明 |
|---|---|
| 抓取 | 并发请求 `feeds`，支持 RSS 2.0 / Atom / RDF；失败写入 `health_<ymd>.json`，不影响其他源 |
| 评分 | 标题命中关键词数 × `authority` + 板块加分，再按发布时间衰减（见 [scoring.md](scoring.md)） |
| 去重 | URL 规范化 → 标题前缀 → SimHash（可选，默认关） |
| 候选池 | 地区保底 + 每源上限（默认 80 条候选、每源 5 条） |
| 深读 | 候选前 10 条抓原文节选写入 `_deep` |
| 观察名单 | `watch.keywords` 正则命中 + 排除词 + 时间窗 → `watch.json`（默认「外媒看中国」） |
| 历史召回 | 从过去 30 天已发布简报按候选标题召回旧闻 → `history_hits.json` |

`prepare` 不调用任何模型；它只产出「输入包」。

### 4.2 Agent 模式

任何能读写本地文件的 AI Agent 都可以（Claude Code、Codex、OpenClaw 等）。推荐把 `prompts/editor.md` 作为系统提示或任务说明，再给它一句：

> 读 `prompts/editor.md` 和 `config.json`，按其中的契约读取 `data/latest.json`、`data/watch.json`、`data/history_hits.json`，写出 `data/<YYYYMMDD>news.json`，然后运行 `python -m newsradar publish data/<YYYYMMDD>news.json`。退出码非 0 就按报错修改重跑，不要绕过闸门。

要点：

- Agent 只做选题与写稿，不抓取、不改链接；`sources[].url` 只能复制候选/观察/历史里的链接。
- 有历史命中时才写 `note: "※ 背景：…"`；无命中不写。
- `publish` 校验不过（退出码 3）不会渲染；错误里最常见的是 URL 无法溯源。

### 4.3 API 模式

```jsonc
"editor": {
  "mode": "api",
  "api": {
    "base_url": "https://api.openai.com/v1",
    "api_key_env": "NEWSRADAR_API_KEY",
    "model": "gpt-4o-mini",
    "temperature": 0.3,
    "max_tokens": 4096,
    "timeout": 180,
    "max_retries": 1
  }
}
```

`base_url` 是任何 OpenAI 兼容地址，常见写法：

| 服务 | base_url | model 示例 |
|---|---|---|
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 通义千问（兼容模式） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5:14b` |

密钥放环境变量（`api_key_env` 写的是变量名，不是密钥）：

```bash
export NEWSRADAR_API_KEY=sk-xxx          # Linux/macOS
set NEWSRADAR_API_KEY=sk-xxx             # Windows cmd
$env:NEWSRADAR_API_KEY="sk-xxx"          # Windows PowerShell
```

流程：`editor` 拼 prompt（板块 + 候选 + 观察名单 + 历史命中 + 写稿规则）→ 调接口 → 解析 JSON → 校验；校验不过带错误清单重试一次；仍失败就用候选池机械成稿（`mode: "mechanical"`、`fallback_reason` 写明原因），页面页脚标注「机械兜底」。

### 4.4 机械模式

不调模型，直接从候选池每板块取前几条成稿：

```bash
python -m newsradar run --mechanical
```

适合断网、首次验证配置、或自己用别的工具二次加工。

### 4.5 publish 闸门与退出码

`publish` 是唯一出图入口，依次做：校验（字段/枚举/URL 溯源）→ 规范化 → 渲染 HTML + TXT → 归档 → deliver 钩子。

| 退出码 | 含义 |
|---|---|
| 0 | 成功，最后一行打印 HTML 绝对路径 |
| 2 | 文件不存在或 JSON 无法解析 |
| 3 | 校验失败（不渲染、不产出 HTML） |

## 5. 投递：deliver 钩子

核心只负责生成文件。要把 HTML 作为附件发微信、发邮件或上传，配置一个命令即可：

```jsonc
"deliver": { "command": "python /opt/scripts/send_wechat.py \"{html}\"" }
```

- `{html}` 会替换为 HTML 的绝对路径；不写占位符则路径追加在命令末尾。
- 同时会设置环境变量 `NEWSRADAR_HTML`。
- 钩子退出码非 0 只打印告警，不影响已发布文件。

## 6. 每天自动跑

Linux 用 cron 或 systemd timer，Windows 用任务计划程序，示例见 [workflow.md](workflow.md#定时运行)。

API 模式最简单：

```cron
30 6 * * * cd /opt/newsradar && NEWSRADAR_API_KEY=sk-xxx python3 -m newsradar run >> data/cron.log 2>&1
```

## 7. 常见自定义

| 想做的事 | 改哪里 |
|---|---|
| 给地理板块每个地区保底 5 条 | `diversity.region_floor.min_per_region: 5` |
| 某个源刷屏 | 调低该源 `authority` 或 `diversity.max_per_source` |
| 让「气候」「健康」更容易进候选 | 调大 `scoring.section_bonus` |
| 换观察名单主题（比如只看 AI 监管） | 改 `watch.keywords` / `watch.exclude`，`watch.section` 指到对应板块 |
| 旧闻回看窗口更短/更长 | `history.days`；每条候选最多几条旧闻 `history.top` |
| 只要 8 条候选 | `diversity.top_n: 8` |
| 关掉 SimHash / 打开 | `dedup.simhash` |
| 改输出文件名 | `render.output_html / output_txt / output_json` 里的 `{ymd}` 模板 |
| 不要归档 | `publish.archive: false` |

## 8. 排障

| 现象 | 处理 |
|---|---|
| `config not found` | 先 `python -m newsradar init` |
| 某源一直失败 | 看 `data/health_<ymd>.json` 的 `failures[].error`；DNS/超时多半需要代理；`ParseError` 说明地址不是有效 RSS |
| `publish` 退出 3，报「URL 无法溯源」 | 只能复制候选 / 观察名单 / 历史命中里的链接；查不到就只写 `{"name": "媒体名"}` |
| `publish` 退出 3，报 type/confidence | 每条必须写 `type`（事实/评论/传闻）与 `confidence`（高/中/低） |
| API 模式变成机械兜底 | 看 `data/<ymd>news.json` 的 `fallback_reason`：密钥、base_url、模型名、超时 |
| 没有「※ 背景」 | 看 `data/history_hits.json` 的 `queries_with_hits`；为 0 表示没有相近旧闻，正常 |
| 页面出现 `⚠️` | 渲染对缺 type/confidence 自动兜底并告警，建议回改 JSON 重发 |
| 历史为空 | `history` 读的是 `data/*news.json` 与 `archive/*/digest.json`，第一天运行还没有历史，正常 |

## 9. 数据与隐私

- 全部数据都在本机 `data/` 与 `archive/`，不上传任何第三方（除你自己配置的 LLM API）。
- `.gitignore` 已忽略 `config.json`、`data/`、`archive/`，不要把自己的配置与密钥提交进仓库。
- 要恢复一个空环境：删掉 `data/` 与 `archive/` 重新 `prepare` 即可；`config.json` 可重新 `init`。
