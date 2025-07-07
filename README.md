# mini-code

轻量级 AI 编程 Agent —— Claude Code 核心架构的教学级复刻，支持多模型切换。

> 📖 本项目参考 [learn-claude-code](https://github.com/LifeError/learn-claude-code) 的设计思路，
> 在其基础上进行模块化解耦，并将 Anthropic SDK 替换为通用模型工厂，支持 DeepSeek / Qwen 等国产模型。

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置模型
cp config.yaml.example config.yaml
# 编辑 config.yaml: 设置 active_provider 和 api_key

# 3. 运行
python main.py
```

## 模型支持

通过 `config.yaml` 一键切换，无需改代码：

| 模型 | provider | 获取 API Key |
|------|----------|--------------|
| DeepSeek | `deepseek` | [platform.deepseek.com](https://platform.deepseek.com/api_keys) |
| 通义千问 | `qwen` | [dashscope.console.aliyun.com](https://dashscope.console.aliyun.com/apiKey) |
| Kimi | `kimi` | [platform.moonshot.cn](https://platform.moonshot.cn/console) |
| 智谱 GLM | `zhipu` | [open.bigmodel.cn](https://open.bigmodel.cn/usercenter/apikeys) |
| Anthropic | `anthropic` | 需额外安装 `pip install anthropic` |

## 项目架构

```
总行数: ~3000 Python (43 个源文件)     入门文件: main.py (335行)
```

```
                        ┌─────────────┐
                        │   main.py   │  CLI 入口 + agent 编排循环
                        └──────┬──────┘
                               │
          ┌────────────────────┼────────────────────┐
          ▼                    ▼                    ▼
    ┌──────────┐        ┌──────────┐         ┌──────────┐
    │ config/  │        │providers/│         │  utils/  │
    │ 常量/路径 │        │ 模型工厂  │         │ 工具函数  │
    │ 配置读取  │        │ 多模型适配 │         │ 格式化    │
    └──────────┘        └──────────┘         └──────────┘
          │                    │                    │
          └────────────────────┼────────────────────┘
                               │
              ┌────────────────┴────────────────┐
              │          agent_loop              │
              │  注入 → 准备 → 调LLM → 执行工具   │
              └────────────────┬────────────────┘
                               │
    ┌──────────┬──────────┬────┴────┬──────────┬──────────┐
    ▼          ▼          ▼         ▼          ▼          ▼
┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐
│hooks/ │ │agents/│ │ tools/│ │context│ │ cron/ │ │recovery│
│权限   │ │子Agent│ │26工具 │ │上下文 │ │定时   │ │重试   │
│日志   │ │teammate│ │bash  │ │压缩   │ │调度   │ │降级   │
│拦截   │ │subagent│ │task  │ │记忆   │ │持久化 │ │恢复   │
└───────┘ └───────┘ └───────┘ └───────┘ └───────┘ └───────┘
                               │
                         ┌─────┴─────┐
                         ▼           ▼
                    ┌───────┐   ┌───────┐
                    │ core/ │   │  mcp/ │
                    │Task   │   │客户端  │
                    │Worktree│  │Mock服务│
                    │MsgBus │   │       │
                    └───────┘   └───────┘
```

## 模块速查表

### 第一层：基础设施

| 模块 | 行 | 职责 | 关键函数/类 |
|------|----|------|------------|
| `utils/terminal.py` | 35 | 线程安全终端输出，保护 readline 输入行 | `terminal_print()` |
| `utils/format.py` | 64 | 消息块格式工具，兼容 dict/object 两种块类型 | `has_tool_use()`, `extract_text()`, `block_type()` |
| `config/settings.py` | 161 | 路径常量、LLM 默认值、安全规则、provider 配置加载 | `load_provider_config()`, `is_debug()` |

### 第二层：模型工厂

| 模块 | 行 | 职责 | 关键类/函数 |
|------|----|------|------------|
| `providers/base.py` | 38 | 抽象接口：`LLMResponse` 数据类 + `BaseProvider` 抽象类 | `LLMResponse`, `BaseProvider.chat()` |
| `providers/anthropic.py` | 59 | 保留兼容 — Anthropic 原生 SDK 适配 | `AnthropicProvider` |
| `providers/openai_compatible.py` | 250 | **主力** — 将 OpenAI 格式双向转换为内部格式 | `OpenAICompatibleProvider` |
| `providers/__init__.py` | 66 | 工厂函数 + 单例，自动降级到环境变量 | `get_provider()`, `create_provider()` |

**设计要点**: 内部消息格式保持 Anthropic-like（`[{type:"tool_use",name,...}]`），`openai_compatible.py` 负责双向转换。

### 第三层：领域对象（core/）

| 模块 | 行 | 职责 | 关键函数 |
|------|----|------|----------|
| `core/task.py` | 126 | Task CRUD + 依赖关系管理 + JSON 文件持久化 | `create_task()`, `claim_task()`, `complete_task()`, `can_start()` |
| `core/worktree.py` | 111 | Git worktree 的创建/删除/保留，含变更检测 | `create_worktree()`, `remove_worktree()` |
| `core/message_bus.py` | 41 | 追加式 JSONL 邮箱，Agent 间异步通信 | `MessageBus.send()`, `MessageBus.read_inbox()` |

**依赖关系**: task 和 worktree 互相引用（worktree 需要 `load_task`，task 需要 `bind_task_to_worktree`），通过函数参数解耦。

### 第四层：独立子系统（mcp/ cron/ recovery/）

| 模块 | 行 | 职责 | 关键函数 |
|------|----|------|----------|
| `mcp/client.py` | 77 | MCP 客户端：工具发现 + 命名空间前缀 `mcp__{server}__{tool}` | `connect_mcp()`, `get_mcp_tools_and_handlers()` |
| `mcp/mock_servers.py` | 49 | 两个教学 mock：`docs`(搜索+版本) 和 `deploy`(触发+状态) | `_mock_server_docs()`, `_mock_server_deploy()` |
| `cron/scheduler.py` | 202 | 5 字段 cron 解析/校验/持久化/调度循环 | `schedule_job()`, `cron_matches()`, `validate_cron()` |
| `recovery/retry.py` | 62 | 指数退避重试、529 模型降级、prompt-too-long 检测 | `with_retry()`, `is_prompt_too_long_error()` |

### 第五层：工具系统（tools/）

| 模块 | 行 | 职责 |
|------|----|------|
| `tools/__init__.py` | 205 | **总控**：26 个工具定义 + `BUILTIN_HANDLERS` + `assemble_tool_pool()` |
| `tools/bash_tools.py` | 35 | Shell 命令执行 + 慢操作检测（install/build/test） |
| `tools/file_tools.py` | 65 | 文件 read/write/edit/glob + 路径安全检查 |
| `tools/todo.py` | 37 | 会话级 TODO 列表（仅内存） |
| `tools/task_tools.py` | 43 | Task 的创建/列举/领取/完成 |
| `tools/cron_tools.py` | 26 | Cron 定时任务的增删查 |
| `tools/team_tools.py` | 28 | 创建 teammate / 发消息 / 查收件箱 |
| `tools/protocol_tools.py` | 80 | 请求-响应协议：shutdown / plan approval |
| `tools/worktree_tools.py` | 15 | Worktree 工具 |
| `tools/mcp_tools.py` | 7 | MCP 连接工具 |
| `tools/skill_tools.py` | 62 | YAML-frontmatter 技能文件发现和加载 |
| `tools/background.py` | 71 | 慢操作异步执行 + task_notification 注入 |

### 第六层：Agent 运行时（agents/）

| 模块 | 行 | 职责 | 调用方式 |
|------|----|------|----------|
| `agents/subagent.py` | 99 | 同步子 agent：主循环通过 `task` 工具调用，等待结果返回 | 最多 30 轮迭代 |
| `agents/teammate.py` | 262 | 自治线程 agent：独立 LLM 循环、邮箱通信、plan 审批门控 | `spawn_teammate` 工具触发 |
| `agents/autonomous.py` | 48 | 空闲轮询：检查邮箱 → 扫描未领取 task → 自动认领 | 被 teammate 调用 |

### 第七层：上下文与编排（context/ hooks/）

| 模块 | 行 | 职责 |
|------|----|------|
| `context/prompt.py` | 43 | 每轮从 live context 动态组装 system prompt |
| `context/memory.py` | 17 | 从 `.memory/MEMORY.md` 注入长期记忆 |
| `context/compaction.py` | 149 | 4 层压缩管道：budget → snip → micro → LLM 摘要 |
| `hooks/__init__.py` | 24 | 事件注册/触发引擎 |
| `hooks/builtins.py` | 71 | 内置钩子：权限拦截、命令审计、输出监控 |

### 入口

| 模块 | 行 | 职责 |
|------|----|------|
| `main.py` | 335 | CLI REPL + agent_loop 主编排 + cron 自动运行线程 |

## 核心设计模式

### 1. 工具调度模式
```
模型返回 tool_use 块 → 权限钩子拦截 → 后台判断 → Handler 执行 → 结果拼回消息
```

### 2. 消息格式不变式
内部消息始终保持 Anthropic 格式；OpenAI 适配仅发生在 `providers/openai_compatible.py` 的 `_convert_messages()` 和 `_convert_response()`。

### 3. 消息 ↔ 对象的桥接
`openai_compatible.py` 用 `_make_block()` 将 dict 转为简易对象，使 `block.type`/`block.name` 属性访问同时兼容 dict 和对象。

### 4. Agent 通信协议
```
teammate → (MessageBus) → lead 邮箱 (JSONL)
lead → (check_inbox) → consume_lead_inbox → 路由协议回复
```

## 数据持久化一览

| 数据 | 位置 | 生命周期 |
|------|------|----------|
| Task | `.tasks/*.json` | 持久，手动管理 |
| Cron（durable） | `.scheduled_tasks.json` | 下次启动自动恢复 |
| Cron（session） | 内存 | 进程退出消失 |
| 对话日志 | `.transcripts/transcript_*.jsonl` | 触发 compaction 时写入 |
| API 错误 | `.transcripts/api_error_*.json` | 不覆盖，手动清理 |
| 消息邮箱 | `.mailboxes/*.jsonl` | 读取即清空 |
| TODO | 内存 | 每次运行清空 |
| MCP 连接 | 内存 | 每次运行需重新 connect |

## 运行期配置

| 方式 | 例子 | 优先级 |
|------|------|--------|
| `config.yaml` | `debug: true` | 最高 |
| `.env` 文件 | `MINICODE_DEBUG=1` | 中 |
| 环境变量 | `DEEPSEEK_API_KEY=sk-xxx` | 低 |

## 扩展指南

**添加新模型**（如豆包/百川）：
1. 在 `config.yaml` 的 `providers` 下加一项，`type: openai_compatible`
2. 无需改代码 — 所有 OpenAI 兼容 API 自动支持

**添加自定义 Provider**：
1. 新建 `providers/my_provider.py`，继承 `BaseProvider`
2. 实现 `chat()` 方法，返回 `LLMResponse`
3. 在 `providers/__init__.py` 的 `create_provider()` 中加判断分支

**添加新工具**：
1. 在 `tools/` 下新建或扩展文件，写 handler 函数
2. 在 `tools/__init__.py` 的 `BUILTIN_TOOLS` 加定义，`BUILTIN_HANDLERS` 加映射

## 参考项目

- [learn-claude-code](https://github.com/LifeError/learn-claude-code) — 本项目原始参考，单文件 Claude Code 教学实现
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) — Anthropic 官方 CLI Agent

## License

MIT
