# 多会话 Agent 工具调用后端

一个基于 FastAPI、DeepSeek OpenAI 兼容接口和 SQLite 实现的单 Agent 后端项目。

项目接收用户消息，保存多轮对话历史，调用大模型完成决策。当模型请求工具时，后端执行工具、记录执行状态，并把结果回传给模型继续推理，直到生成最终回答或达到最大工具调用步骤。

## 项目目标

本项目主要验证以下 Agent 工程问题：

- 如何在模型无法直接执行代码的情况下实现 Tool Calling。
- 如何支持一次任务中的多轮工具调用。
- 如何保存不同用户会话的上下文。
- 如何持久化工具调用参数、结果和失败原因。
- 如何避免工具无限循环和越权访问。
- 如何使用假模型进行无网络、无 API 消耗的测试。

> 项目定位：求职与学习项目，不是生产级高并发 Agent 平台。

## 已实现功能

- 基于 FastAPI 的 HTTP API。
- 使用 DeepSeek Chat Completions 兼容接口。
- 按 session_id 隔离多个会话。
- 保存并恢复多轮消息历史。
- 根据模型返回的 tool_calls 执行工具。
- 支持多轮“模型 → 工具 → 模型”循环。
- 单轮最多执行 5 次模型调用，避免无限循环。
- 保存工具 pending、success、failed 执行状态。
- 保存工具名称、参数、结果、错误和完成时间。
- 工具执行失败后，将错误作为 tool 消息回传模型。
- 文件写入限制在 workspace 目录内。
- 文件写入前通过服务端终端进行人工确认。
- 提供 `/health` 健康检查。
- 使用假模型完成离线接口测试。

## 扩展工具

| 工具 | 作用 | 特征 |
|---|---|---|
| `get_current_time` | 返回当前系统时间 | 只读 |
| `add_numbers` | 计算两个整数之和 | 只读 |
| `write_local_file` | 写入 workspace 内文件 | 有副作用，需要人工确认 |

文件写入限制：

- 必须在 workspace 目录内。
- 内容不得超过 5000 字符。
- 路径解析后通过 `Path.relative_to()` 防止目录穿越。
- 用户拒绝后记录为工具执行失败。

## 整体架构

```mermaid
flowchart LR
    C[浏览器 / Swagger / TestClient] -->|POST /chat| F[FastAPI]
    F --> A[Agent 循环]
    A -->|messages| M[DeepSeek OpenAI 兼容接口]
    M -->|content| R[最终回答]
    M -->|tool_calls| T[工具执行器]
    T --> U[get_current_time / add_numbers / write_local_file]
    T -->|pending / success / failed| D[(SQLite)]
    F -->|会话与消息| D
    T -->|tool 消息| A
    A -->|最终 assistant 消息| D
    R --> C
```

### 一次请求的完整流程

1. 客户端向 `POST /chat` 发送 session_id 和用户消息。
2. FastAPI 使用 Pydantic 校验请求。
3. 数据库根据 session_id 获取或创建会话。
4. 从数据库读取该会话历史。
5. 保存用户消息，并把当前用户消息加入模型上下文。
6. 调用模型。
7. 如果模型返回 tool_calls：
   - 保存 assistant 工具请求。
   - 为每个工具调用创建 pending 记录。
   - 执行工具。
   - 更新工具状态为 success 或 failed。
   - 保存带 tool_call_id 的 tool 消息。
   - 将工具结果加入上下文，再次调用模型。
8. 如果模型返回普通 content，保存 assistant 最终回答并结束。
9. 超过最大循环次数时返回受控提示。

## 技术栈

- Python 3.11+
- FastAPI
- Pydantic
- Uvicorn
- OpenAI Python SDK
- DeepSeek Chat API
- SQLite
- uv
- FastAPI TestClient

## 数据模型

### conversation

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER | 自增主键 |
| session_id | TEXT | 唯一会话标识 |
| created_time | DATETIME | 会话创建时间 |
| updated_time | DATETIME | 会话更新时间字段 |

### message

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER | 自增主键 |
| conversation_id | INTEGER | 外键，关联 conversation.id |
| role | TEXT | system、user、assistant、tool |
| content | TEXT | 消息内容，工具请求时可以为空 |
| created_time | DATETIME | 消息创建时间 |
| tool_call_json | TEXT | assistant 工具请求的 JSON 数组 |
| tool_call_id | TEXT | tool 消息对应的模型工具调用 ID |

### tool_calls

| 字段 | 类型 | 说明 |
|---|---|---|
| id | INTEGER | 自增主键 |
| conversation_id | INTEGER | 外键，关联会话 |
| assistant_message_id | INTEGER | 外键，关联发起请求的 assistant 消息 |
| provider_call_id | TEXT | 模型返回的唯一工具调用 ID |
| tool_name | TEXT | 工具名称 |
| arguments_json | TEXT | JSON 格式的工具参数 |
| status | TEXT | pending、running、success、failed、cancelled |
| errors_text | TEXT | 失败原因 |
| result | TEXT | 工具执行结果 |
| created_time | DATETIME | 执行记录创建时间 |
| finished_time | DATETIME | 执行完成时间 |

同一会话中的 `(conversation_id, provider_call_id)` 设有联合唯一约束，避免重复记录同一个工具调用。

## API

### 健康检查

```http
GET /health
```

响应：

```json
{
  "status": "ok"
}
```

### 发送消息

```http
POST /chat
Content-Type: application/json
```

请求：

```json
{
  "session_id": "demo-session",
  "message": "计算 1 加 2"
}
```

响应：

```json
{
  "reply": "计算完成"
}
```

## 快速开始

### 环境要求

- Python 3.11 或更高版本
- uv

### 安装依赖

在项目根目录执行：

```powershell
uv sync
```

### 配置环境变量

复制环境变量模板：

```powershell
Copy-Item .env.example .env
```

编辑 `.env`：

```dotenv
DEEPSEEK_API_KEY=你的 DeepSeek API Key
DEEPSEEK_MODEL=deepseek-chat
```

`.env` 已被 `.gitignore` 排除，不要把真实 API Key 提交到 Git。

### 启动服务

```powershell
uv run uvicorn main:app --reload
```

访问：

- API 文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/health>

## 测试

项目包含以下测试脚本：

| 测试 | 验证内容 |
|---|---|
| `test_database.py` | 会话复用、消息读写、工具状态与唯一约束 |
| `test_health_api.py` | GET `/health` 是否返回 200 和固定状态 |
| `test_chat_api.py` | 假模型普通聊天与数据库保存 |
| `test_chat_tool_api.py` | 工具成功调用、结果回传与状态持久化 |
| `test_chat_tool_failure_api.py` | 未知工具失败记录与错误回传 |

运行：

```powershell
uv run python test_database.py
uv run python test_health_api.py
uv run python test_chat_api.py
uv run python test_chat_tool_api.py
uv run python test_chat_tool_failure_api.py
```

接口测试使用 FakeClient 模拟模型响应，不会调用真实 DeepSeek，也不会产生 API 消耗。

## 设计取舍

### 使用 SQLite 而不是 JSON 文件

SQLite 支持关系表、外键、事务和索引，能够保存会话、消息和工具执行状态，避免每次整体重写 JSON 文件。

### 使用状态字段记录工具生命周期

每次工具执行需要区分成功、失败和运行状态，否则无法判断工具错误是否已经回传模型。

### 限制 Agent 最大步骤

模型可能与工具形成循环，因此设置最大循环次数，避免无限执行和成本失控。

### 使用假模型进行测试

假模型可以确定第一次返回工具请求、第二次返回最终回答，从而稳定验证路由、循环、数据库和工具逻辑，不依赖外部 API 稳定性。

### 文件操作限制在 workspace

工具自身检查最终路径是否位于 workspace 内，不依赖模型是否遵守提示词。

## 当前限制

- 尚未提供自定义前端页面，目前使用 FastAPI Swagger 进行接口测试。
- 尚未实现登录、用户和权限系统；session_id 不是安全边界。
- 文件写入确认依赖服务端终端的 `input()`，不适合公开多用户部署。
- 尚未实现 SSE 流式响应。
- 尚未实现 RAG、Skill、MCP 和多智能体。
- SQLite 适合本地单服务项目，尚未迁移到 PostgreSQL。
- 尚未进行 Docker 化部署、并发压测和生产环境监控。

## 后续可扩展方向

- 增加用户表、身份认证和会话归属校验。
- 将服务端终端确认改为受控审批接口。
- 增加工具执行超时、重试和取消。
- 增加 SSE 流式回答。
- 增加对话查询和工具执行记录查询接口。
- 使用 Docker 部署。
- 将 SQLite 迁移到 PostgreSQL。
- 增加文档检索与引用功能，形成 RAG Agent。