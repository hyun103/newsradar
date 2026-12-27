# 评分与筛选

新闻雷达的筛选全部是确定性的（不调模型），目的：把 1,000+ 条原始 RSS 条目压到几十条候选，再交给编辑环节做语义判断。

## 1. 评分（`rank.score_entries`）

```
score = 命中关键词数 × authority
      + deep_dive_bonus（源标记 deep_dive 时）
      + section_bonus[section]
score ×= long_title.factor（标题长度 > long_title.min_chars 时）
score ×= age_decay（第一条满足 age > older_than_days 的规则）
```

- 关键词：`scoring.keywords` 列表，对**标题**做小写子串匹配，命中一个 +1。
- `authority`：优先取源配置的 `authority`，缺省 `default_authority`。
- 时效衰减：`published` 解析失败则视为未知、不衰减。默认 >30 天 ×0.15，>7 天 ×0.40，>3 天 ×0.75。
- 分数保留一位小数写到 `_score`，年龄写到 `_age_days`。

调参建议：

- 想看更多某类话题 → 往 `keywords` 里加词（中英文都可，但源多为英文标题）。
- 某源太强势 → 调低它的 `authority`，或调低 `diversity.max_per_source`。
- 气候/健康等小板块条目少 → 用 `section_bonus` 给保底分。

## 2. 去重

按分数从高到低：

1. **URL 规范化**（始终开启）：小写 scheme/host、去 fragment、剔除 `utm_*` 与常见追踪参数（`fbclid/gclid/msclkid/...`）、query 排序、去尾斜杠。同 URL 只留最高分。
2. **标题前缀**（始终开启）：去标点小写后取前 60 字符作为 key，重复的丢弃。
3. **SimHash**（`dedup.simhash`，默认关）：标题 + 摘要前 200 字的字符 3-gram → 64 位指纹，汉明距离 ≤ `simhash_max_distance` 视为同事件，保留先出现（分数更高）的一条。`health_*.json` 的 `simhash_removed` 可观察命中量，稳定有效再打开。

## 3. 候选池（`rank.select_top`）

1. **地区保底**：`diversity.region_floor` 指定的板块（默认 `geo`）里，每个 `region` 先按分数各取 `min_per_region` 条。
2. **每源上限 + 按分数填充**：所有条目按分数从高到低填到 `top_n`，任意源最多 `max_per_source` 条（保底条目也计入上限）。

结果写入 `data/latest.json` 的 `entries[]`，统计写到 `data/health_<ymd>.json`：

```jsonc
"stats": {
  "entries_raw": 1346,
  "after_url_dedup": 1180, "url_dup_removed": 166,
  "after_title_dedup": 1102, "title_dup_removed": 78,
  "after_simhash": 1102, "simhash_removed": 0,
  "top": 80
}
```

## 4. 观察名单（`watch.py`）与历史召回（`history.py`）

- 观察名单按正则命中 + 排除词 + 时间窗从**本次抓到的全部条目**（含未进候选池的）里筛，输出 `data/watch.json`。
- 历史召回对候选池前 120 条标题（+摘要）与过往简报条目做 TF-IDF 余弦，输出 `data/history_hits.json`。

## 5. 编辑环节的选择

编辑不做全量打分，只在候选池（约 80 条）里选 8–20 条写稿。规则见 `prompts/editor.md`。
