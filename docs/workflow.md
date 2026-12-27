# 每日流程与部署

## 一条完整链路

```
python -m newsradar prepare        # fetch → rank → deep_dive → watch → history
  → (Agent 写 data/<ymd>news.json | python -m newsradar editor)
python -m newsradar publish <news.json>
```

`prepare` 读 `config.json` 的 `feeds`，并发抓取（`http.concurrency`），写：

| 文件 | 内容 |
|---|---|
| `data/latest.json` | 候选池（`entries[]`）与 `total_entries`、`by_section` |
| `data/brief.txt` | 候选池纯文本，便于快速浏览 |
| `data/health_<ymd>.json` | 逐源失败、去重统计 |
| `data/watch.json` | 观察名单命中（`watch.enabled`） |
| `data/history_hits.json` | 历史召回（`history.enabled`） |

`history` 的语料是已有的 `data/*news.json` 与 `archive/*/digest.json`，所以**第一天没有历史命中是正常的**，从第二天起逐步积累。

## 投递钩子

核心只负责把 HTML/TXT 写到 `data/` 和 `archive/`。要发微信、邮件、上传静态站，用 `config.deliver.command`：

```jsonc
"deliver": { "command": "python /opt/scripts/send_wechat.py \"{html}\"" }
```

- `{html}` 会被替换为 HTML 绝对路径；没有占位符时路径追加到命令末尾。
- 也会设置环境变量 `NEWSRADAR_HTML`。
- 命令失败只打印告警，不影响已生成的文件。

## 定时运行

### cron（Linux）

```cron
# 每天 06:30 准备输入（Agent 模式）
30 6 * * * cd /opt/newsradar && python3 -m newsradar prepare >> data/cron.log 2>&1

# 或者 API 模式一键跑完
30 6 * * * cd /opt/newsradar && NEWSRADAR_API_KEY=sk-... python3 -m newsradar run >> data/cron.log 2>&1
```

### systemd timer（Linux）

`/etc/systemd/system/newsradar.service`：

```ini
[Unit]
Description=NewsRadar daily run
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/opt/newsradar
Environment=NEWSRADAR_API_KEY=sk-...
ExecStart=/usr/bin/python3 -m newsradar run
```

`/etc/systemd/system/newsradar.timer`：

```ini
[Unit]
Description=Run NewsRadar every morning

[Timer]
OnCalendar=*-*-* 06:30:00
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
systemctl enable --now newsradar.timer
journalctl -u newsradar.service -n 50
```

### Windows 任务计划程序

新建任务 → 操作：程序 `python`，参数 `-m newsradar run`，起始于仓库目录。

## 代理（中国大陆网络）

`config.proxy.url` 指向本地代理（如 Clash 等本地代理 `http://127.0.0.1:1080`），`direct_domains` 里的域名直连；也可以用环境变量 `NEWSRADAR_PROXY` 临时覆盖。

## 排障

| 现象 | 处理 |
|---|---|
| `config not found` | 先 `python -m newsradar init` |
| 某些源失败 | 看 `data/health_<ymd>.json` 的 `failures[]`；`json` 文件里能看到错误类型 |
| `publish` 退出 3 | 按 stderr 的 `✗` 逐条改 JSON（URL 溯源失败最常见：只能复制候选里的链接） |
| API 模式显示「机械兜底」 | 看 `data/<ymd>news.json` 的 `fallback_reason`；检查密钥、模型名、`base_url` |
| HTML 里有 `⚠️` 警告 | 渲染时对缺失字段自动兜底（type→事实、confidence→中），建议回改 JSON 后重发 |
| 第二天没有背景 | 看 `data/history_hits.json` 的 `queries_with_hits`；为 0 说明没有相近旧闻，不是故障 |
