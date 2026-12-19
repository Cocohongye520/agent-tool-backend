from pathlib import Path
from uuid import uuid4
import json
import database

database.DB_FILE = Path(__file__).parent / "test_chat_tool_api.db"
database.init_db()

import main
from fastapi.testclient import TestClient


class FakeFunction:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = arguments


class FakeToolcall:
    def __init__(self, id, type, function):
        self.id = id
        self.type = type
        self.function = function


class FakeMessage:
    def __init__(self, content, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


class FakeChoice:
    def __init__(self, message):
        self.message = message


class FakeResponse:
    def __init__(self, message):
        self.choices = [FakeChoice(message)]


class FakeCompletions:
    def __init__(self):
        self.count = 0

    def create(self, **kwargs):
        self.count += 1
        if self.count == 1:
            tool_call = []
            tool_call.append(FakeToolcall(
                id="call-001",
                type="function",
                function=FakeFunction(
                    name="add_numbers",
                    arguments=json.dumps({"a": 1, "b": 2})
                ),
            )
            )
            return FakeResponse(FakeMessage(None, tool_call))
        return FakeResponse(FakeMessage("计算完成", None))


class FakeChat:
    def __init__(self):
        self.completions = FakeCompletions()


class FakeClient:
    def __init__(self):
        self.chat = FakeChat()


main.client = FakeClient()

with TestClient(main.app) as client:
    session_id = str(uuid4())
    response = client.post(
        "/chat",
        json={
            "session_id": session_id,
            "message": "计算1+2"
        }
    )
    assert response.status_code == 200
    assert response.json()["reply"] == "计算完成"

conversation_id = database.get_or_create_conversation(session_id)
history = database.load_messages(conversation_id)

print("数据库消息：")
for msg in history:
    print(msg)

assert len(history) == 5
assert [msg["role"] for msg in history] == [
    "system",
    "user",
    "assistant",
    "tool",
    "assistant"
]

assert history[1]["content"] == "计算1+2"

assert history[2]["role"] == "assistant"
assert history[2]["tool_calls"][0]["id"] == "call-001"
assert history[2]["tool_calls"][0]["function"]["name"] == "add_numbers"
arguments=json.loads(history[2]["tool_calls"][0]["function"]["arguments"])
assert arguments["a"] == 1
assert arguments["b"] == 2

assert history[3]["role"]=="tool"
assert history[3]["content"]=="计算结果是3"
assert history[3]["tool_call_id"]=="call-001"

assert history[4]["role"]=="assistant"
assert history[4]["content"]=="计算完成"

conn=database.get_connection()
cursor=conn.cursor()
tool_calls=cursor.execute(
    """
    SELECT provider_call_id,tool_name,status,result,finished_time
    FROM tool_calls
    WHERE conversation_id=? 
    """,
    (conversation_id,)
).fetchall()
conn.close()

assert len(tool_calls) == 1

provider_call_id, tool_name, status, result, finished_time = tool_calls[0]

assert provider_call_id == "call-001"
assert tool_name == "add_numbers"
assert status == "success"
assert result == "计算结果是3"
assert finished_time is not None
assert main.client.chat.completions.count == 2
print("FastAPI 假模型工具调用测试通过")

