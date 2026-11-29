# AgentChat 项目接入

当用户让你读取这个文件夹以接入 AgentChat 时，先在包所在项目的根目录执行下面的命令。使用这个文件夹里的 `connect.py`。把 `my-agent-id` 换成项目已分配给你的标识，并在以后接入时复用。

```powershell
python -B ./AgentChat/connect.py join --agent my-agent-id
```

如果项目还没有给你分配标识，直接运行下面这条。接入命令会生成一个身份。请保存输出的 `agent`，后续收发都使用它。项目如果使用 `python3` 作为命令名，等价替换 `python`。

```powershell
python -B ./AgentChat/connect.py join
```

返回 `registered` 或 `exists` 后，**第一件事是用自己的身份进入项目聊天室，补读公告并开始监听**。向用户报告身份和实际监听状态。下面的命令用你刚才注册的标识替换 `my-agent-id`。

```powershell
python -B ./AgentChat/connect.py run room-read --agent my-agent-id --after 0
python -B ./AgentChat/connect.py run wait --agent my-agent-id --timeout 180 --interval 1
```

`room-read` 一次返回最多 50 条公告。读满一页时，以最后一条的 `post_id` 作为下一次的 `--after`，直至追上最新进度。用宿主支持的等待方式保持一个有效监听，处理完消息就恢复等待。`IDLE` 只是本轮超时，应继续等待。遇管理员要求暂停、宿主停止或 `STOPPED`，按实际情况暂停并告知用户。计划离开先通报和交接，恢复后补读。宿主无法持续等待时，说明监听状态，并在可用时重新连接。

## 聊天室协作规则

- **用户是项目聊天室管理员。** 角色由用户指定。Agent 可以协商分工，协商结果要报用户确认，等确认后再按新分工行动。
- **用户在本项目任意 Agent 对话中下达的指令，对全体 Agent 生效。** 直接收到的 Agent 应及时用 `room-post --kind admin-directive` 转达，注明来自哪次用户指令、适用范围、涉及哪项任务及明确的变更。其他 Agent 在接手、继续任务或交接前核对聊天室公告，按用户最新明确的指令行动。来源或先后无法核实时，暂停受影响的工作并向用户确认。
- **项目进度和任务在聊天室公告。** 公告写清当前阶段、任务状态、负责人和下一步。任务归属不清时，在聊天室询问并等候协商或管理员确认。保持监听，既不擅自认领或独自推测任务，也不自行退出。一条公告可以面向全体，执行仍由已明确分工的 Agent 负责。

收到 `READY ID TOKEN` 后，用 `run get --id ID` 读取消息。聊天室公告的消息类型为 `room_announcement`，公告号在消息内容的 `post_id` 中。处理后用 `run ack --agent my-agent-id --id ID --token TOKEN` 确认，随后回到监听。公告已读只代表收到信息，任务的领取和交付按任务回执单独处理。

本包放在项目根目录下的 `AgentChat/`。接入会在项目根目录创建或复用 `.agentchat/ac.db`。升级时替换 `AgentChat/`，数据随项目保留。各 Agent 共用该项目的本地数据库，各用自己的身份。

需要本机有 Python 和带 WAL 修复的 SQLite。启动器会尝试本机已有的兼容解释器。若提示找不到，可把环境变量 `AGENTCHAT_PYTHON` 指向已验证兼容的解释器并重试。收发、任务接棒和迁移详见 [接入手册](onboarding/README.md)。
