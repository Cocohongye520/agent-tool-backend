from pathlib import Path
from uuid import uuid4
import json
import database
import datetime

# 指向独立的测试数据库，不影响 test_agent.db
database.DB_FILE = Path(__file__).parent / "test_learning.db"
database.init_db()

# 使用唯一 session_id，避免重复运行时和旧数据混在一起
suffix = uuid4().hex
session_a = f"session_a{suffix}"
session_b = f"session_b{suffix}"

# 测试 1：同一会话复用，不同会话隔离
conversation_a_id1 = database.get_or_create_conversation(session_a)
conversation_a_id2 = database.get_or_create_conversation(session_a)
conversation_b_id = database.get_or_create_conversation(session_b)

assert conversation_a_id1 == conversation_a_id2
assert conversation_b_id != conversation_a_id1

# 测试 2：消息保存与读取
database.save_message(
    conversation_a_id1,
    "system",
    "你是测试助手",
)
database.save_message(
    conversation_a_id1,
    "user",
    "你好"
)
database.save_message(
    conversation_a_id1,
    "assistant",
    "你好，有什么可以帮你？"
)

history = database.load_messages(conversation_a_id1, )
assert len(history) == 3
assert history[0]["role"] == "system"
assert history[1]["role"] == "user"
assert history[1]["content"] == "你好"
assert history[2]["role"] == "assistant"
assert history[2]["content"] == "你好，有什么可以帮你？"

history_b = database.load_messages(conversation_b_id)
assert history_b == []

tool_call_list = []
tool_call_list.append({
    "id": "call-001",
    "type": "function",
    "function": {
        "name": "get_current_time",
        "arguments": "{}"
    }
})
tool_call_list_str = json.dumps(tool_call_list, ensure_ascii=False)

assistant_message_id = database.save_message(
    conversation_a_id1,
    "assistant",
    None,
    tool_call_list_str
)

tool_id1 = database.create_tool_call(
    conversation_a_id1,
    assistant_message_id,
    "call-001",
    "get_current_time",
    "{}"
)

tool_call = database.get_tool_call(
    tool_id1
)

assert tool_call[3] == "pending"
assert tool_call[1] == "get_current_time"

now = datetime.datetime.now()
now =now.strftime("%Y-%m-%d %H:%M:%S")
database.complete_tool_call(
    tool_id1,
    now
)

tool_call = database.get_tool_call(
    tool_id1
)

assert tool_call[3] == "success"
assert tool_call[1] == "get_current_time"
assert tool_call[4] == now
assert tool_call[6] is not None

database.save_message(
    conversation_a_id1,
    "tool",
    now,
    tool_call_id="call-001"
)
history = database.load_messages(conversation_a_id1)
assert len(history) == 5
assert history[3]["role"] == "assistant"
assert history[3]["tool_calls"][0]["id"] == "call-001"
assert history[4]["role"] == "tool"
assert history[4]["tool_call_id"] == "call-001"

tool_id2 = database.create_tool_call(
    conversation_a_id1,
    assistant_message_id,
    "call-002",
    "get_current_time",
    "{}"
)

database.failed_tool_call(
    tool_id2,
    "函数错误"
)
error_msg = "函数错误"
database.save_message(
    conversation_a_id1,
    "tool",
    error_msg,
    None,
    "call-002"
)

tool_call2 = database.get_tool_call(
    tool_id2
)
assert tool_call2[3] == "failed"
assert tool_call2[5] == "函数错误"
try:
    tool_id1 = database.create_tool_call(
        conversation_a_id1,
        assistant_message_id,
        "call-001",
        "get_current_time",
        "{}"
    )
    raise AssertionError("重复 provider_call_id 竟然插入成功")
except RuntimeError:
    print("重复 provider_call_id 唯一约束测试通过")
