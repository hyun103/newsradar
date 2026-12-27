# Changelog

## 1.0.0 - 2026-12-27

首个开源版本。

- 配置驱动的管线：`feeds / sections / scoring / diversity / watch / history / editor / render / publish` 全部在 `config.json`
- 板块由配置定义（默认 7 板块：地缘焦点 / 外媒看中国 / 大宗商品 / 科技 / 气候 / 健康 / 其他），加板块不用改代码
- 抓取：RSS 2.0 / Atom / RDF 并发抓取，逐源失败记录到 `health_<ymd>.json`
- 筛选：关键词 × 权威度 × 时效衰减，URL 规范化 / 标题 / SimHash 去重，每源上限 + 地区保底
- 观察名单（正则关键词 + 排除词 + 时间窗），默认预设「外媒看中国」
- 历史召回 `history_search`：TF-IDF 召回过去 30 天已发布简报里的相关旧闻，供写稿时补「※ 背景：…」（思路来自 Horizon）
- 编辑环节：Agent 契约（`prompts/editor.md`）或 OpenAI 兼容 API（校验失败带错误清单重试一次，再失败机械兜底）
- 发布闸门：字段/枚举/URL 溯源校验 → 单文件 HTML（paper 复古报纸 / dark 深色情报两套主题）+ TXT → 归档 → 可选 deliver 钩子
- 55 个 stdlib unittest 用例 + 本地模拟源/模拟 LLM 端点
