# 编辑契约（摘要）

完整可执行版见 [`prompts/editor.md`](../prompts/editor.md)。这里列出字段约束与校验规则，便于写自己的编辑器。

## 输入文件

- `data/latest.json`：`entries[]`（`title`、`title_cn`、`summary`、`link`、`source`、`section`、`region`、`country`、`published`、`_score`、可选 `_deep`）
- `data/watch.json`：`entries[]`（同候选结构）
- `data/history_hits.json`：`queries[] = {query, matches[] = {date,title,snippet,url,score}}`
- `data/health_<ymd>.json`：`sources_failed`、`stats`

## 输出

`data/<YYYYMMDD>news.json`，顶层字段：`date`、`weekday`、`stats{raw,picked,failed,quality}`、`regions[]`、`sections[]`（可选 `generated_at`）。

每个 section：`key`、`title`（可选）、`prices[]`（可选）、`items[]`。

每个 item：`title`、`body`、`type`（事实/评论/传闻）、`confidence`（高/中/低）、可选 `highlight`、可选 `note`、`sources[]`（`{name, url?}`）。

## 校验（`newsradar/validate.py`）

| 检查 | 级别 |
|---|---|
| `sections[].key` 在配置的板块列表里 | 错误 |
| `title` 非空、`body` 非空 | 错误 |
| `type` ∈ {事实,评论,传闻}；`confidence` ∈ {高,中,低} | 错误 |
| `title` 不含 `**`；`body` 不含「看点」 | 错误 |
| `sources[].url` 为 http(s) 且在候选/观察/历史命中的 URL 集合内 | 错误（UNVERIFIED） |
| 同一 URL 用于两条不同标题 | 错误 |
| `note` 以 `※` 开头；长度 ≤ `publish.note_max_chars` | 警告 |
| 价格卡 `name/value` 必填、`dir` 合法、`change` 像 `+1.23%`、`note` 非空 | 错误/警告 |

`publish` 在渲染前跑同一套校验；渲染器对软问题（缺 type/confidence、未知板块）会再兜底一次并告警，但闸门不会让带错误的 JSON 出图。

## 校验函数 API

```python
from newsradar.validate import validate_digest, traceable_urls
errors, warnings = validate_digest(payload, cfg, allowed_urls=traceable_urls(cfg))
```
