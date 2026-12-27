# Contributing

欢迎提 Issue 和 PR：新源、新板块预设、评分改进、版面主题、文档修正都欢迎。

## 开发环境

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -t . -v
```

- 运行时只依赖 `requests` 和标准库；新增运行时依赖请先在 Issue 里讨论。
- 测试使用标准库 `unittest`，用本地 HTTP 服务模拟 RSS 与 LLM 端点，**不要写访问外网的测试**。

## 提 PR 前

1. 测试全部通过。
2. 如果改了配置字段或 JSON 契约，同步更新 `README.md`、`docs/` 与 `presets/world-news.json`。
3. 不要提交个人配置（`config.json`）、`data/`、`archive/`、密钥或私有源地址。
4. 改动版面时在 PR 描述里附一张 `examples/sample-output.html` 渲染后的截图。

## 添加一个新源

在 `config.json`（或 `presets/world-news.json`）的 `feeds` 里加一条：

```json
{"name": "Example", "url": "https://example.com/feed/", "section": "tech",
 "region": "全球", "country": "国际", "authority": 0.8, "enabled": true}
```

先在本地 `python -m newsradar prepare` 看它是否出现在 `data/health_<ymd>.json` 的 `failures` 里。

## 添加一个新板块（预设）

1. 在 `sections` 数组里加一项 `{key, name, nav, emoji, color, paper_color}`。
2. 把部分 `feeds` 的 `section` 指向它（或让 `watch.section` 指向它）。
3. 不用改任何 Python 代码。

## License

提交 PR 即表示你同意以 MIT 协议贡献代码。
