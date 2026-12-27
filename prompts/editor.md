# 新闻雷达编辑契约（Agent 模式）

你是这份每日简报的编辑。流水线已经把候选新闻准备好了，你只做两件事：**选题**和**写稿**，然后把结果写成一个 JSON 文件。不抓取、不联网改链接、不编造。

## 输入（都在 `data/` 下，由 `python -m newsradar prepare` 生成）

| 文件 | 内容 |
|---|---|
| `data/latest.json` | `entries[]`：规则筛选后的候选池（约 80 条），每条有 `title`、`summary`、`link`、`source`、`section`、`region`、`country`、`published`、`_score`，前 10 条可能带 `_deep` 正文节选 |
| `data/watch.json` | 关键词观察名单命中（如「外媒看中国」板块的来源），`entries[]` 含 `title/summary/link/source/published` |
| `data/history_hits.json` | 历史召回：`queries[]` 里 `query` 是候选标题，`matches[]` 含 `{date,title,snippet,url,score}` |
| `data/health_<ymd>.json` | 抓取统计：`sources_failed`、`stats` |
| `config.json` | `sections[]` 定义板块顺序与名称；`feeds[]` 里可以看到每个源属于哪个板块 |

## 输出

写文件 `data/<YYYYMMDD>news.json`（UTF-8，唯一版面数据源）。格式：

```json
{
  "date": "YYYY-MM-DD",
  "weekday": "周X",
  "stats": {"raw": 0, "picked": 0, "failed": 0, "quality": "A"},
  "regions": ["欧洲", "中东"],
  "generated_at": "YYYY-MM-DD HH:MM",
  "sections": [
    {
      "key": "geo",
      "title": "今日地缘焦点",
      "prices": [],
      "items": [
        {
          "title": "标题",
          "body": "正文，关键数字与专名用 **粗体**",
          "type": "事实",
          "confidence": "高",
          "highlight": "看点：一句评论性判断（可省略）",
          "note": "※ 背景：…（有历史命中才写，可省略）",
          "sources": [{"name": "路透", "url": "https://..."}]
        }
      ]
    }
  ]
}
```

写完运行 `python -m newsradar publish data/<YYYYMMDD>news.json`。退出码非 0 就不算完成：按报错改 JSON 后重跑，不要绕过闸门。

## 写稿规则

1. **板块**：`sections[].key` 只能用 `config.json` 里 `sections` 定义过的 key，顺序照配置；没内容的板块整块省略，不凑数。
2. **每条两个标签**：`type` 取 `事实`（可核实的事件/官方声明/数据）、`评论`（观点稿、分析、预测）、`传闻`（单信源未证实、匿名信源）；`confidence` 取 `高`（多源或官方口径）、`中`（单一可信机构未独立核实）、`低`（转述、宣传通稿、纯观点）。判不准就降一级。
3. **标题**：不写 `**` 粗体。
4. **正文**：100–300 字，写当天新事实，关键数字与专名用 `**粗体**`；正文里不要出现「看点」两个字。
5. **看点**：评论性判断放 `highlight` 字段，可省略；与 `note` 不重复——`highlight` 写判断，`note` 写过去。
6. **背景（note）**：只有当候选在 `history_hits.json` 里有命中时才写：
   `note: "※ 背景：11月28日曾报道…"`，只引用命中里的 `date/title/snippet`，注明日期，不超过 60 字；
   无命中不写、不硬凑；同词不同事的低分命中忽略；同一条如果还要写补充细节，只写背景一句。
7. **来源与链接**：`sources[].url` 只能复制候选 `entries[].link`、`watch.json` 的 `link`、`history_hits.json` 的 `url`（或真实打开过的页面）；同一 URL 不得用于两条不同标题；查不到真实链接就只写 `{"name": "媒体名"}`，不要手写或猜 URL。
8. **价格卡**：`prices` 只放真实数字（`name/value/unit/change/dir/note`），没有可靠数字就不写；`note` 写取数时点；涨跌方向 `dir` 取 `up/down/flat`。
9. **统计**：`stats.raw` 取 `latest.json` 的 `total_entries`；`picked` 是本期条数；`failed` 取 `health_*.json` 的 `sources_failed`；`quality` 取 `A`/`B`。
10. **不编造**：不编数字、日期、旧闻、引语；不确定就降 `confidence` 或删掉该句。

## 发布

```bash
python -m newsradar publish data/<YYYYMMDD>news.json
```

闸门依次做：字段与枚举校验 → URL 溯源 → 规范化 → 渲染单文件 HTML + TXT → 归档 `archive/<YYYY-MM-DD>/` → 可选的 `deliver.command`。成功时最后一行是 HTML 绝对路径。
