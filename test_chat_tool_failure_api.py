import json
from pathlib import Path
from uuid import uuid4
import database

database.DB_FILE = Path(__file__).parent / "test_chat_tool_failure_api.db"
database.init_db()

# 必须在 database.DB_FILE 设置之后再导入 main
# 因为 main.py 顶部会执行 database.init_db()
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
    def __init__(self, content, tool_calls):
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
            tool_calls = []
            tool_calls.append(
                FakeToolcall(
                    id="call-fail-001",
                    type="function",
                    function=FakeFunction(
                        name="unknown_tool",
                        arguments="{}"
                    )
                )
            )
            return FakeResponse(FakeMessage(None, tool_calls))
        return FakeResponse(FakeMessage("工具失败已处理", None))


class FakeChat:
    def __init__(self):
        self.completions = FakeCompletions()


class FakeClient:
    def __init__(self):
        self.chat = FakeChat()


main.client = FakeClient()

session_id = str(uuid4())

with TestClient(main.app) as client:
    response = client.post(
        "/chat",
        json={
            "session_id": session_id,
            "message": "计算1+2"
        }
    )

assert response.status_code == 200
assert response.json()["reply"] == "工具失败已处理"

conversation_id = database.get_or_create_conversation(session_id)
history = database.load_messages(conversation_id)

print("数据库消息：")
for msg in history:
    print(msg)

assert [msg["role"] for msg in history] == [
    "system",
    "user",
    "assistant",
    "tool",
    "assistant"
]

assert history[0]["role"] == "system"
assert history[1]["role"] == "user"
assert history[1]["content"] == "计算1+2"
assert history[2]["role"] == "assistant"
assert history[2]["tool_calls"][0]["id"] == "call-fail-001"
assert history[2]["tool_calls"][0]["function"]["name"] == "unknown_tool"

assert history[3]["role"] == "tool"
assert history[3]["tool_call_id"] == "call-fail-001"
assert "工具执行失败" in history[3]["content"]
assert "未知工具" in history[3]["content"]

assert history[4]["role"] == "assistant"
assert history[4]["content"] == "工具失败已处理"

conn = database.get_connection()
cursor = conn.cursor()
tool_calls = cursor.execute(
    """
    SELECT provider_call_id,tool_name,status,errors_text,created_time
    FROM tool_calls
    WHERE conversation_id =?
    """,
    (conversation_id,)
).fetchall()
conn.close()
assert len(tool_calls) == 1

provider_call_id, tool_name, status, errors_text, create_time = tool_calls[0]
assert provider_call_id == "call-fail-001"
assert tool_name == "unknown_tool"
assert status == "failed"
assert "工具执行失败" in errors_text
assert create_time is not None
assert main.client.chat.completions.count == 2
print("FastAPI 假模型工具错误调用测试通过")
