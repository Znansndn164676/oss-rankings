# OSS Rankings · 开源项目榜单每日自动更新

用 GitHub Actions 每天定时抓取 GitHub Trending（总榜 + Python / Java / Go / Rust 分榜）和 Android 开源榜（topic:android 的 Kotlin / Java 高星项目），
与上次快照对比后输出 `data.json`，供书签导航页的更新提醒横幅读取。

## 目录结构

```
.
├── .github/
│   └── workflows/
│       └── update.yml          # 定时任务：每天北京时间 08:00 / 20:00 抓取并提交
├── scripts/
│   └── fetch_trending.py       # 抓取脚本：Trending -> 对比快照 -> data.json
├── data.json                   # 最新榜单变化（页面读取这个文件）
├── snapshot.json               # 上次抓取的完整快照（对比基准）
└── README.md
```

## 工作流程

1. Actions 按 `cron` 触发（UTC 00:00 与 12:00，对应北京时间 08:00 与 20:00），也可手动 `workflow_dispatch`。
2. `scripts/fetch_trending.py` 抓取 5 个榜单的 HTML，解析项目名、简介、语言、总 Star、今日新增 Star。
3. 与 `snapshot.json` 对比，得出「新上榜项目」「排名上升项目」，按今日新增 Star / 上升位次排序、跨榜去重，各取前 8。
4. 写入 `data.json` 并覆盖 `snapshot.json`；若文件有变化，由 Actions 机器人提交回仓库。
5. 导航页从 `raw.githubusercontent.com/<owner>/<repo>/main/data.json` 拉取最新结果（该域名允许跨域），
   与页面本地数据比较更新时间后取较新的一份展示。

## 数据格式（data.json）

```json
{
  "lastUpdate": "2026-12-16 20:29",
  "summary": "榜单已更新 · 3 个新项目上榜、1 个项目排名上升",
  "isFirst": false,
  "newRepos": [{"name": "owner/repo", "desc": "...", "lang": "Python", "total": "1,234", "today": "+123", "board": "total"}],
  "movers":   [{"name": "owner/repo", "up": 2, "board": "python"}],
  "errors": [],
  "boardCounts": {"total": 12, "python": 12, "java": 22, "go": 22, "rust": 12}
}
```

## 本地手动运行

```bash
pip install requests beautifulsoup4
python scripts/fetch_trending.py
```

## 注意事项

- GitHub Actions 的 `schedule` 在高峰期可能有几分钟延迟，属正常现象。
- 首次运行若没有 `snapshot.json`，会建立基线（`isFirst: true`），下一次起才有变化提醒。
- 若 GitHub Trending 页面结构改版导致解析不到数据，脚本会退出且不提交，保持上一次数据不变。
