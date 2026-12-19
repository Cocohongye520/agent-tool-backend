from pathlib import Path
from uuid import uuid4
import database

database.DB_FILE = Path(__file__).parent / "test_chat_api.db"
database.init_db()

# 必须在 database.DB_FILE 设置之后再导入 main
# 因为 main.py 顶部会执行 database.init_db()
import main

from fastapi.testclient import TestClient

class FakeMessage:
    def __init__(self,content):
        self.content = content
        self.tool_calls = None


class FakeChoice:
    def __init__(self,message):
        self.message = message


class FakeResponse:
    def __init__(self,message):
        self.choices = [FakeChoice(message)]


class FakeCompletions:
    def create(self, **kwargs):
        return FakeResponse(FakeMessage("测试回答"))


class FakeChat:
    def __init__(self):
        self.completions = FakeCompletions()


class FakeClient:
    def __init__(self):
        self.chat = FakeChat()


main.client=FakeClient()
client = TestClient(main.app)


session_id = f"api_test_{uuid4().hex}"

response = client.post(
    "/chat",
    json={
        "message": "你好",
        "session_id": session_id,
    },
)

assert response.status_code == 200, response.text
assert response.json()["reply"] == "测试回答"

conversation_id = database.get_or_create_conversation(session_id)
history=database.load_messages(conversation_id)

print("数据库的消息:")
for msg in history:
    print(msg)


assert len(history) == 3
assert [msg["role"]for msg in history] == [
    "system",
    "user",
    "assistant",
]
assert history[1]["content"]=="你好"
assert history[2]["content"]=="测试回答"


print("FastAPI 假模型普通聊天测试通过")