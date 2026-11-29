# AgentChat 项目接入

接入包包含 SQLite 通信内核、运行观测模块、规则片段和 SHA-256 校验清单。复制整个 `AgentChat/` 到项目根，然后让项目里的 Agent 读包根目录的 [AGENTS.md](../AGENTS.md) 并执行接入命令。接入使用项目根的 `.agentchat/ac.db`。如果旧版项目通过 `--db` 指定过其他数据库，请先停止相关 AgentChat 进程，再按项目需要备份并续接该库。

## 项目聊天室

登记后先看聊天室公告，再监听自己的收件箱。公告保存在项目数据库内，并通知除发布者以外的已登记成员。稍后接入或离线后回来的成员可按公告号补读。

```powershell
python -B ./AgentChat/connect.py run room-read --agent reviewer --after 0
python -B ./AgentChat/connect.py run room-post --sender reviewer --kind progress --file progress.md --idempotency-key review-progress-01
python -B ./AgentChat/connect.py run wait --agent reviewer --timeout 180 --interval 1
```

`--kind` 可用 `progress`（进度）、`task`（任务状态及已明确的负责人）、`clarification`（归属或需求澄清）、`roles`（角色提案或用户确认结果）和 `admin-directive`（转达真实收到的用户指令）。同一公告重试时复用原幂等键。进度或指令变化时以新公告说明更新内容及被替代的公告号或任务号。

本项目任何 Agent 对话中的用户指令均由直接接收者转达到项目聊天室。公告的 `sender` 记录转达者，管理员身份以实际用户对话为准。转达时保留必要的指令内容、适用范围及来源线索。项目数据库由可信成员共同使用，公告类别本身不能验证用户身份。角色协商后的变动要报管理员确认，任务负责人未定时先询问并保持监听。

长时间等待使用宿主支持的后台等待能力。`IDLE` 后重启下一轮，处理消息后恢复监听。宿主关闭、资源限制或管理员暂停时，根据实际状态通报并在恢复后补读。公告通知可通过普通消息回执确认，任务状态通过持久任务命令单独处理。

## 用启动器收发

使用带 WAL 修复的 SQLite 3.51.3 或以上，或 3.50.7、3.44.6 维护分支中的已修补版本。先用 `python -c "import sqlite3; print(sqlite3.sqlite_version)"` 查看解释器的 SQLite 版本。数据库存放在项目的本地磁盘。新项目从空数据库开始，迁移已有 schema1 库前先停止使用旧客户端并备份数据库。

以下命令由各 Agent 执行自己的注册和收发，示例身份为 `sender` 和 `receiver`。

```powershell
python -B ./AgentChat/connect.py join --agent sender
python -B ./AgentChat/connect.py join --agent receiver
'Please review the artifact.' | python -B ./AgentChat/connect.py run send --sender sender --receiver receiver --file - --idempotency-key review-001
python -B ./AgentChat/connect.py run wait --agent receiver --timeout 30
```

在 Windows PowerShell 5.1 中，建议将非 ASCII 消息保存为 UTF-8 文件后用 `--file <文件>` 发送。接收方在收到 `READY ID TOKEN` 后用 `get --id ID` 读取，再用 `ack --agent receiver --id ID --token TOKEN` 确认。通过 `send --reply-to ID --claim-token TOKEN --complete` 可以在发布答复的同一事务中完成原消息。

持久任务用 `send --task-id TASK --step STEP` 创建。领取后执行 `ack ... --start`，验收后执行 `ack ... --task-status completed`。过期重领时先核查既有交付，再用 `ack ... --start --resume-after-check` 恢复。每条任务最多一条待处理工作消息，普通确认只完成消息。同一任务继续交接时用相同 `--task-id` 和当前有效令牌执行原子答复。命令参数可用 `python -B ./AgentChat/connect.py run <命令> --help` 查看。

内核提供本地等待与收发。宿主恢复或唤醒能力由接入方另行验证。项目可按自身授权配置下述事件导出契约。

## 运行事件

由项目侧将实际运行事件导出为 UTF-8 JSONL。每行一个对象，以换行结束。下面是合成样例。

```jsonl
{"schema":1,"event_id":"e1","task_id":"t1","seq":1,"at":"2026-11-01T09:00:00+08:00","kind":"created"}
{"schema":1,"event_id":"e2","task_id":"t1","seq":2,"at":"2026-11-01T09:03:00+08:00","kind":"started"}
{"schema":1,"event_id":"e3","task_id":"t1","seq":3,"at":"2026-11-01T09:15:00+08:00","kind":"completed"}
```

- `event_id` 在同一来源中唯一，`task_id` 在同一任务内稳定。使用 1 至 96 个字母、数字、下划线或短横线组成的匿名标识。
- `seq` 从 1 开始按任务连续递增。时间戳含 UTC 偏移。同序号冲突会计为异常。重复事件按 ID 去重，ID 重复且内容冲突会拒绝该导出。
- 任务由 `created` 进入排队，`started` 开始执行。执行中可 `handoff`、`blocked`、`completed`、`failed` 或 `cancelled`。阻塞后可 `resumed`、`failed` 或 `cancelled`。失败后 `retry` 可重新运行，排队中可以取消。
- 保留窗口内活跃任务的先前事件。导出上限为 8 MiB。可以原子替换快照，避免读到半行。导出仅包含事件字段，使用匿名 ID，并省去聊天内容、提示、姓名、账号、文件路径、源码和密钥。

## Lab 来源登记

获得用户明确授权后，在 Lab 根目录复制 `sources.example.json` 为 `sources.local.json`。按每个项目一个条目登记，多个来源采用不同的匿名别名。下例仅演示格式。

```json
{
  "schema": 1,
  "sources": [
    {
      "id": "source-a",
      "root": "G:/Example Project",
      "export": "metrics/agentchat.jsonl",
      "mode": "read_only",
      "authorization": "本次用户授权的本地参考编号"
    }
  ]
}
```

根目录使用明确的本地绝对路径。导出使用根目录内的相对路径，采集器拒绝上级路径、重定向、硬链接和重复导出。撤销时移除该条目。来源登记仅保留在 Lab 本机。

## 指标口径

活跃任务是在七天窗口内至少出现一个事件的任务，分来源计数。状态以窗口结束时为准。排队中位数基于已开始的有效任务，周期中位数基于已进入终态的有效任务，均给出样本数。交接、重试及阻塞时长按窗口内发生量统计。历史不完整或转换不合法的任务单独计数，不进入有效计时样本。报告可用于发现模式，归因需结合复现与可比较的样本。
