# 多 AI 接力流程

这个仓库的 PR 按“起稿 → 一审 → 改稿 → 二审 → 拍板”接力，由 `relay` Action 自动维护进度卡片并推送 Telegram。
完整说明见 [agent-relay-board](https://github.com/QianmoNai/agent-relay-board#readme)。

## AI 怎么发信号

在评论或 review 的**第一行**写前缀加结论，用谁的账号发都行：

| 谁 | 第一行写 | 效果 |
|---|---|---|
| 写手 | `[Claude·写] 完成` | 起稿 → 一审；改稿 → 二审 |
| 一审 | `[Codex·审] 通过` / `需要修改` | 进入二审 / 改稿 |
| 二审 | `[Gemini·审] 通过` 或 `需要修改` | 进入待拍板 |
| 逐条意见 | `[Codex·审] 第 3 行……` | 不换阶段，只计入意见数 |

PR 开出时自动进入 `阶段:1-起稿`；手动加阶段标签也可以，其他阶段标签会被自动清掉。负责方读 PR 描述里的“本轮分工”表格。

## 文件

- `.github/workflows/relay.yml`：只负责触发，逻辑引用自 agent-relay-board 的可复用 workflow，那边升级这里自动跟上
- `.github/pull_request_template.md`：PR 模板

推送需要仓库 Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。没配置时只更新卡片。
