# NewsRadar · 每日新闻雷达

自托管的每日新闻简报系统：**RSS 抓取 → 规则评分筛选 → AI 选题写稿 → 校验闸门 → 单文件 HTML**。

只依赖 `requests` 和 Python 标准库，没有数据库、没有常驻服务、没有外部前端资源；产出是一份可直接离线打开、或作为微信/邮件附件发送的单文件 HTML。数据全程在自己机器上。

- 中文优先，面向中文读者；所有源、板块、评分、主题都能在 `config.json` 里改
- 每个板块是一个 JSON 数组，**想加板块不用改代码**
- 确定性筛选（关键词 × 权威度 × 时效衰减，每源上限、地区保底）先把上千条压到几十条，LLM 只做选题与写稿
- 编辑环节两种模式：**Agent 模式**（任何 AI Agent 按契约写 JSON）与 **OpenAI 兼容 API 模式**（内置，校验不过带错误清单重试一次，仍失败退机械模式，断网不断更）
- 发布闸门：字段、枚举、URL 溯源（只能引用候选里的链接）、禁止编造日期/旧闻，不过校验不渲染
- `history_search`：从过去 30 天已发布简报里召回相关旧闻，让模型给连续剧新闻补一句「※ 背景：…」
- 版面两套主题：`paper`（复古报纸，默认）与 `dark`（深色情报简报）

![样例输出](docs/assets/screenshot.png)

> 样例由 [`examples/sample-news.json`](examples/sample-news.json) 渲染，完整文件见 [`examples/sample-output.html`](examples/sample-output.html)。详细用法见 **[docs/usage.md](docs/usage.md)**。

## 工作原理

```
feeds (RSS/Atom/RDF)
      │  fetch.py      并发抓取，逐源记录失败
      ▼
rank.py              关键词×权威度×时效衰减 → URL/标题/SimHash 去重 → 每源上限+地区保底
      │
      ├─ deep_dive    抓取 Top N 正文节选（可选）
      ├─ watch.py     关键词观察名单（如「外媒看中国」）
      └─ history.py   从过去 N 天已发布简报召回旧闻（TF-IDF，纯本地）
      ▼
data/latest.json · watch.json · history_hits.json · health_YYYYMMDD.json
      ▼
editor.py            模式 A：任何 Agent 按 prompts/editor.md 写 news.json
                     模式 B：调 OpenAI 兼容 API 写出 news.json
      ▼
publish.py           validate.py（字段/枚举/URL 溯源）→ render.py → data/<ymd>newsradar.html
      │              校验不过 → 不渲染、不出图
      ▼
archive/<YYYY-MM-DD>/ + 可选 deliver 命令
```

## 快速开始

需要 Python 3.10+。完整版（含配置改法、投递、排障）见 [docs/usage.md](docs/usage.md)。

```bash
git clone <repo-url> && cd newsradar
pip install -r requirements.txt

# 1) 用预设生成配置（35 个公开 RSS 源 + 7 个板块 + 涉华观察名单）
python -m newsradar init --preset world-news
# 产物：./config.json、./data/

# 2) 抓取 + 打分 + 去重 + 观察名单 + 历史召回（2–5 分钟，取决于网络）
python -m newsradar prepare

# 3A) Agent 模式：让任意 AI Agent 按 prompts/editor.md 读取 data/ 下的输入，
#     写出 data/<YYYYMMDD>news.json，然后发布：
python -m newsradar publish data/20261207news.json

# 3B) 或 API 模式：改 config.json 的 editor.mode = "api" 并设置 NEWSRADAR_API_KEY
export NEWSRADAR_API_KEY=sk-...
python -m newsradar editor
python -m newsradar publish data/20261207news.json

# 3C) 或完全不用 LLM，直接从候选池机械成稿（断网/调试）：
python -m newsradar run --mechanical
```

产出：

| 文件 | 说明 |
|---|---|
| `data/<ymd>newsradar.html` | 单文件 HTML（CSS/JS 内联，零外链），双击即看 |
| `data/<ymd>newsradar.txt` | 纯文本版，便于跨天去重与检索 |
| `data/<ymd>news.json` | 当日结构化清单（也是 `history_search` 的语料） |
| `data/health_<ymd>.json` | 逐源抓取失败与去重统计 |
| `archive/<YYYY-MM-DD>/` | 当日 digest.json + HTML + TXT 归档 |

示例输出见 [`examples/sample-output.html`](examples/sample-output.html)（由 `examples/sample-news.json` 渲染）。

## 命令速查

```bash
python -m newsradar init [--preset world-news] [--dir DIR] [--force]
python -m newsradar prepare [--today YYYY-MM-DD]     # 抓取→评分→去重→深读→watch→history
python -m newsradar watch                            # 只跑关键词观察名单 → data/watch.json
python -m newsradar history [--days 30] [--query Q]  # 只跑历史召回 → data/history_hits.json
python -m newsradar editor [--mechanical]            # 调 API（或机械成稿）→ data/<ymd>news.json
python -m newsradar validate <news.json>             # 校验，退出码 0/2/3
python -m newsradar render <news.json> [--check] [--theme paper|dark] [--outdir DIR]
python -m newsradar publish <news.json>              # 闸门：校验→渲染→归档→deliver
python -m newsradar run [--mechanical]               # 一键：prepare → editor → publish
```

全局选项 `-c/--config PATH`（默认 `./config.json` 或环境变量 `NEWSRADAR_CONFIG`）。

退出码：`0` 正常；`2` 配置/JSON 不可读；`3` 校验失败（不渲染）；`4` 渲染失败。

## 两种编辑模式

### Agent 模式（默认）

`prepare` 把输入写进 `data/`，`prompts/editor.md` 是给 Agent 的完整契约：读 `data/latest.json`（候选）、`data/watch.json`（观察名单命中）、`data/history_hits.json`（历史召回），按板块与写稿规则写出 `data/<ymd>news.json`，再 `publish`。不绑定任何厂商或 Agent 工具。

### API 模式

```jsonc
"editor": {
  "mode": "api",
  "api": {
    "base_url": "https://api.openai.com/v1",   // 任何 OpenAI 兼容端点
    "api_key_env": "NEWSRADAR_API_KEY",
    "model": "gpt-4o-mini",
    "max_retries": 1
  }
}
```

一次校验失败会带错误清单重试一次；仍失败则退机械模式成稿（页面页脚会标注「机械兜底」），当天不会断更。

## 配置

`config.json` 由 `presets/world-news.json` 初始化，逐项说明见 [`docs/configuration.md`](docs/configuration.md)。最常改的几项：

| 字段 | 作用 |
|---|---|
| `feeds[]` | 源清单：`name/url/section/region/country/authority/enabled` |
| `sections[]` | 板块：`key/name/nav/emoji/color/paper_color/numbered` |
| `proxy` | `{"url": "http://127.0.0.1:1080", "direct_domains": [...]}`；留空则直连；也可用环境变量 `NEWSRADAR_PROXY` |
| `scoring` | 关键词、权威度默认值、板块加分、时效衰减 |
| `diversity` | 候选池条数、每源上限、地区保底 |
| `watch` | 关键词/排除词/时间窗/产出板块（默认是「外媒看中国」） |
| `history` | 回看天数、每条候选最多几条旧闻、阈值 |
| `editor` | `agent` 或 `api` 及其参数 |
| `render` | 主题、输出文件名模板 |
| `deliver.command` | 可选投递钩子，见下 |

`{html}` 占位符与环境变量 `NEWSRADAR_HTML` 都会传入渲染好的 HTML 绝对路径，例如：

```jsonc
"deliver": { "command": "python /opt/scripts/send_wechat.py \"{html}\"" }
```

失败退出码非 0 只告警，不影响已发布的文件。

## 简报 JSON 契约

```jsonc
{
  "date": "2026-12-07", "weekday": "周一",
  "stats": {"raw": 1346, "picked": 18, "failed": 1, "quality": "A"},
  "regions": ["欧洲", "中东"],
  "sections": [
    {
      "key": "geo", "title": "今日地缘焦点",
      "prices": [{"name": "布伦特原油", "value": "91.63", "unit": "美元/桶",
                  "change": "-1.41%", "dir": "down", "note": "12月4日收盘"}],
      "items": [{
        "title": "标题", "body": "正文，关键数字用 **粗体**",
        "type": "事实", "confidence": "高",
        "highlight": "看点（评论性判断）",
        "note": "※ 背景：11月28日曾报道…",
        "sources": [{"name": "来源", "url": "https://..."}]
      }]
    }
  ]
}
```

校验规则（`validate.py`）：

- `sections[].key` 必须在 `config.sections` 里；`type ∈ {事实,评论,传闻}`；`confidence ∈ {高,中,低}`
- `title` 不写 `**`；`body` 不写「看点」；`note` 以 `※` 开头且不超过 `publish.note_max_chars`
- `sources[].url` 必须出现在候选池 / 观察名单 / 历史召回里（溯源），同一 URL 不得用于两条不同标题
- 价格卡必须有 `name/value`；`dir ∈ {up,down,flat}`；建议写 `note` 取数时点

## 历史召回与「背景」写法

`history` 会读取 `data/*news.json`（含 `archive/` 归档）里过去 N 天的已发布条目，按候选标题做中文 bigram + 拉丁词 TF-IDF 余弦召回，写到 `data/history_hits.json`。编辑规则只允许引用命中里的日期/标题/摘要，写进 `note`：

```
※ 背景：11月28日曾报道双方接近达成程序性安排。
```

无命中不写、不编造、不与 `highlight` 重复。这个机制参考了 [Horizon](https://github.com/Thysrael/Horizon) 的 `history_search` 设计。

## 定时运行

Linux systemd timer / crontab（Agent 模式下）。

```bash
# crontab：每天 06:30 抓取并准备输入；Agent 产出 JSON 后调用 publish
30 6 * * * cd /opt/newsradar && python3 -m newsradar prepare >> data/cron.log 2>&1
```

API 模式一键跑完：

```bash
30 6 * * * cd /opt/newsradar && NEWSRADAR_API_KEY=sk-... python3 -m newsradar run >> data/cron.log 2>&1
```

Windows 任务计划程序：新建任务运行 `python -m newsradar run`，起始目录设为仓库目录。

## 目录结构

```
newsradar/
├─ newsradar/           Python 包（fetch/rank/watch/history/prepare/editor/validate/render/publish/cli）
├─ presets/world-news.json   默认预设（35 个公开源 + 7 板块）
├─ prompts/editor.md   Agent 模式编辑契约
├─ config.example.json 等同预设
├─ examples/           样例 digest、渲染结果、配置
├─ tests/              stdlib unittest（55 个用例）+ 夹具
└─ docs/               使用指南、配置、流程、评分、编辑契约（assets/ 为截图）
```

## 开发与测试

```bash
python -m unittest discover -s tests -t . -v
```

只依赖标准库与 `requests`；测试用本地 HTTP 服务模拟 RSS 源与 LLM 端点，不访问外网。

## 致谢

- 灵感来源：[Thysrael/Horizon](https://github.com/Thysrael/Horizon)（`history_search` / 编辑 Profile 思路）
- 版面：复古报纸（paper）与深色情报简报（dark）两套单文件主题

## License

[MIT](LICENSE)
