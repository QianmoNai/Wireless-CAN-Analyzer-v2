# 多 AI 接力流程

这个仓库的 PR 按“起稿 → 一审 → 改稿 → 二审 → 拍板”接力，由 `relay` Action 自动维护进度卡片并推送 Telegram。
完整说明见 [agent-relay-board](https://github.com/QianmoNai/agent-relay-board#readme)。

## 阶段标签

| 标签 | 负责 | 如何进入 |
|---|---|---|
| `阶段:1-起稿` | 写手（默认 Claude） | PR 开出时自动加 |
| `阶段:2-一审` | 审稿 A（默认 Codex） | 写手完成后手动换标签 |
| `阶段:3-改稿` | 写手 | 一审提交“要求修改/留意见”的 review 后自动进入 |
| `阶段:4-二审` | 审稿 B（默认 Gemini） | 改稿完成后手动换标签；一审直接“通过”也会自动进入 |
| `阶段:5-待拍板` | 仓库主人 | 二审提交 review 后自动进入 |

- 负责方读 PR 描述里的“本轮分工”表格
- 评论前缀：`[Claude·写]`、`[Codex·审]`、`[Gemini·审]`；commit 末尾带 `Agent: 名字`
- 仓库主人自己的 review 不会触发自动换阶段

## 文件

- `.github/workflows/relay.yml`、`.github/scripts/relay.js`：自动化
- `.github/pull_request_template.md`：PR 模板

推送需要仓库 Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。没配置时只更新卡片。
