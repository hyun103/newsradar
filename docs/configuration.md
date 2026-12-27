# 配置说明

配置文件是仓库根目录的 `config.json`（`python -m newsradar init` 会从 `presets/world-news.json` 复制一份）。可以用 `-c/--config` 或环境变量 `NEWSRADAR_CONFIG` 指定其他路径。配置按 `newsradar/config.py` 的 `DEFAULTS` 补全缺省值，所以只需写想改的项。

相对路径都相对 `config.json` 所在目录。

## branding

页面文案与标题。

```jsonc
"branding": {
  "title": "新闻雷达 · 每日简报",
  "subtitle": "NewsRadar Daily Brief",
  "doc_title": "新闻雷达资讯",
  "tagline": "本刊由 NewsRadar 自动生成，事实以原始来源为准"
}
```

## paths

```jsonc
"paths": { "data_dir": "data", "archive_dir": "archive" }
```

`data_dir` 放 `latest.json`、`watch.json`、`history_hits.json`、`health_*.json`、当日 `news.json/html/txt`；`archive_dir/<YYYY-MM-DD>/` 放归档副本。

## http

```jsonc
"http": { "timeout": 15, "concurrency": 12, "verify_tls": true, "user_agent": "Mozilla/5.0 (compatible; NewsRadar/1.0)" }
```

`verify_tls` 为 `false` 时跳过证书校验（部分源在代理环境下需要）。默认 `true`。

## proxy

```jsonc
"proxy": { "url": "http://127.0.0.1:1080", "direct_domains": ["kyivpost.com", "oilprice.com"] }
```

- `url` 留空 = 全部直连。也可用环境变量 `NEWSRADAR_PROXY` 覆盖（非空即生效）。
- 命中 `direct_domains` 的 URL（子串匹配）与 `127.0.0.1/localhost` 不走代理，其余走 `url`。

## feeds

```jsonc
"feeds": [
  {
    "name": "BBC News", "url": "https://feeds.bbci.co.uk/news/rss.xml",
    "section": "geo", "region": "欧洲", "country": "英国",
    "authority": 1.0, "enabled": true
  }
]
```

| 字段 | 说明 |
|---|---|
| `name` | 显示名与 `sources[].name` 的默认来源 |
| `url` | RSS 2.0 / Atom / RDF 地址 |
| `section` | 属于哪个板块（`sections[].key`） |
| `region` / `country` | 用于地区保底与页面「覆盖」 |
| `authority` | 权威度系数（默认 0.5），参与评分 |
| `enabled` | 设为 `false` 可停用，不删条目 |
| `lang` | 可选，不写则按名称猜 |
| `deep_dive` | 可选 `true`，评分时加 `scoring.deep_dive_bonus` |

内置预设是 35 个公开 RSS 源（35 源不一定都可达，按自己的网络环境增删）。

## sections

```jsonc
"sections": [
  { "key": "geo", "name": "今日地缘焦点", "nav": "地缘焦点", "emoji": "🌍",
    "color": "#ff6b35", "paper_color": "#9c2b1b", "numbered": true }
]
```

- 数组顺序就是版面顺序。`key` 是 JSON 里 `sections[].key` 的唯一合法取值。
- `color` 用于 dark 主题，`paper_color` 用于 paper 主题。
- `numbered: true` 的板块在 TXT 版用 `1️⃣ 2️⃣` 编号（默认给 `geo`）。
- **增删改板块不需要改代码**；预设带 7 个板块（geo/china/comm/tech/clim/health/other）。若你删掉 `other`，未知 key 会并入最后一个板块。

## scoring

```jsonc
"scoring": {
  "keywords": ["iran", "trump", "ukraine", "oil price", "..."],
  "default_authority": 0.5,
  "deep_dive_bonus": 10,
  "section_bonus": { "clim": 3, "health": 3 },
  "long_title": { "min_chars": 80, "factor": 1.1 },
  "age_decay": [
    { "older_than_days": 30, "factor": 0.15 },
    { "older_than_days": 7, "factor": 0.40 },
    { "older_than_days": 3, "factor": 0.75 }
  ]
}
```

公式：`score = 标题命中关键词数 × authority + deep_dive_bonus(若源标记) + section_bonus[section]`，再乘 `long_title.factor`（标题超过 `min_chars`），再按 `age_decay` 第一条满足 `age > older_than_days` 的规则衰减。关键词是大小写不敏感的子串匹配。详见 `docs/scoring.md`。

## diversity

```jsonc
"diversity": {
  "top_n": 80,
  "max_per_source": 5,
  "region_floor": { "enabled": true, "section": "geo", "min_per_region": 3 }
}
```

- 候选池上限 `top_n`；每源最多 `max_per_source` 条。
- 地区保底：指定板块（默认 `geo`）每个 `region` 先保底 `min_per_region` 条（同样受每源上限约束），防止某地区被高分源挤出。

## dedup

```jsonc
"dedup": { "simhash": false, "simhash_max_distance": 3 }
```

URL 规范化去重（去 utm 等追踪参数）与标题前缀去重始终开启；SimHash 近似去重默认关闭（中文按字符 3-gram，汉明距离 ≤3 视为重复）。

## deep_dive

```jsonc
"deep_dive": { "enabled": true, "top_n": 10, "max_chars": 2000 }
```

对候选池前 `top_n` 条抓一次原文，提取纯文本截断到 `max_chars`，作为 `_deep` 字段给编辑环节。

## watch

```jsonc
"watch": {
  "enabled": true, "section": "china", "days": 2, "max_items": 60,
  "keywords": ["\\bChina\\b", "北京", "..."],
  "exclude": ["\\bChina Grove\\b", "chinatown"]
}
```

正则关键词（任一命中）+ 排除词，按 `published` 保留最近 `days` 天（时间无法解析的保留）。命中写在 `data/watch.json`，给 `section` 板块（默认「外媒看中国」）当选题源。`keywords` 为空则不做。

## history

```jsonc
"history": { "enabled": true, "days": 30, "top": 2, "min_score": 0.14 }
```

从 `<data_dir>/*news.json`、`<data_dir>/*/news.json`、`<archive_dir>/*/digest.json` 里读早于当天、`days` 内的已发布简报；中文 bigram + 拉丁词 TF-IDF 余弦，分数 ≥ `min_score` 的前 `top` 条作为命中。纯标准库、不联网。

## editor

```jsonc
"editor": {
  "mode": "agent",                  // agent | api
  "mechanical_per_section": 3,      // 机械兜底每板块条数
  "mechanical_max_items": 12,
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

`api_key_env` 是环境变量名，不是密钥本身。`base_url` 可以是任何 OpenAI 兼容的 `/v1` 地址（会自动补 `/chat/completions`）。

## render

```jsonc
"render": {
  "theme": "paper",                       // paper | dark
  "output_html": "{ymd}newsradar.html",
  "output_txt": "{ymd}newsradar.txt",
  "output_json": "{ymd}news.json",
  "max_prices": 6
}
```

`{ymd}` 是 `YYYYMMDD`；也支持 `{date}`。

## publish / deliver

```jsonc
"publish": { "archive": true, "note_max_chars": 120 },
"deliver": { "command": "" }
```

- `archive`：发布后复制到 `archive/<YYYY-MM-DD>/`。
- `note_max_chars`：`note` 的告警阈值。
- `deliver.command`：可选钩子。包含 `{html}` 会被替换成 HTML 绝对路径，否则把路径作为最后一个参数追加；同时设置环境变量 `NEWSRADAR_HTML`。
