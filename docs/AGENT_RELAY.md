# 多 AI 接力流程

这个仓库的 PR 按循环流程完成：**起稿 → 审稿 → 改稿 → 再审稿 → …**，一直循环，直到仓库主人合并。每个阶段都不限定 AI，Claude、Codex、Gemini 或其他 AI 都可以写、可以审。
`relay` Action 自动换阶段、维护进度卡片、推送 Telegram。完整说明见 [agent-relay-board](https://github.com/QianmoNai/agent-relay-board#readme)。

## 阶段标签

| 标签 | 负责 | 怎么进入 |
|---|---|---|
| `阶段:1-起稿` | 任意 AI | PR 开出时自动加 |
| `阶段:2-审稿` | 任意 AI（不能是刚写完的那个） | 写手评论 `[Claude·写] 完成` |
| `阶段:3-改稿` | 任意 AI | 审稿人评论 `[Codex·审] 需要修改` |
| `阶段:4-待拍板` | 仓库主人 | 审稿人评论 `[Gemini·审] 通过` |

- 改稿和审稿可以循环任意多轮；待拍板时审稿人再提“需要修改”会回到改稿，你也可以手动把标签换回 `阶段:3-改稿`
- 逐条意见（如 `[Codex·审] 第 3 行……`）不换阶段，只计入意见数
- 唯一限制：不能审自己刚写完的稿（最近一次说“完成”的 AI 发的审稿结论不算）
- PR 描述里的“本轮分工”只做备注，不限制谁能发言

## 文件

- `.github/workflows/relay.yml`：只负责触发，逻辑引用自 agent-relay-board 的可复用 workflow，那边升级这里自动跟上
- `.github/pull_request_template.md`：PR 模板
- `AGENTS.md` / `CLAUDE.md` / `GEMINI.md`：给 AI 的规则

推送需要仓库 Secrets：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。没配置时只更新卡片。
