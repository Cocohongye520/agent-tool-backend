import json
import database
from fastapi import FastAPI, HTTPException
from openai import OpenAI
import os
from pathlib import Path
from pydantic import BaseModel, Field
from dotenv import load_dotenv
import datetime

# 1. 先定死项目根目录
BASE_DIR = Path(__file__).parent

# 2. 把 .env 里的键值对加载进环境变量
load_dotenv(BASE_DIR / ".env")
MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")  # 没用DEEPSEEK_MODEL就默认deepseek-chat
WORKSPACE_DIR = Path(__file__).parent / "workspace"  # 获取当前 PyCharm 项目的根目录（Path.cwd()），并在后面拼接一个叫 "workspace" 的文件夹路径。
WORKSPACE_DIR.mkdir(exist_ok=True)
# mkdir 意思是 make directory（创建文件夹）
# exist_ok=True 是一个容错参数，意思是：“如果这个文件夹已经存在了，就当我没说，别报错。”

client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"),
    base_url="https://api.deepseek.com/v1",
    timeout=10,
)

app = FastAPI()
database.init_db()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str = "default"


class ChatResponse(BaseModel):  # 请求体 在/docs里面你自己要输入里面这些值然后给函数用
    reply: str = Field(min_length=1, max_length=2000)


def get_current_time() -> str:
    now = datetime.datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")


def add_numbers(a: int, b: int) -> str:
    result = a + b
    return f"计算结果是{result}"


def write_local_file(filepath: str, content: str) -> str:
    if len(content) > 5000:
        raise ValueError("内容超过 5000 字符限制。")
    try:
        target_file = (WORKSPACE_DIR / filepath).resolve()
        try:
            target_file.relative_to(WORKSPACE_DIR.resolve())
        except ValueError:
            raise ValueError(f"拒绝越权访问工作目录以外的路径：{target_file}")
        with open(target_file, "w", encoding="utf-8") as f:
            f.write(content)  # f.write只接受字符串
            return f"成功写入到:{filepath}"
    except Exception as e:
        raise RuntimeError(f"文件写入异常: {str(e)}")


tools = [
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "获取当前的系统时间。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],  # 相当于空,不需要参数
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "add_numbers",
            "description": "获取两个整数之和",
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {
                        "type": "integer",
                        "description": "第一个整数",
                    },
                    "b": {
                        "type": "integer",
                        "description": "第二个整数",
                    }
                },
                "required": ["a", "b"],
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_local_file",
            "description": "将文本写入指定的本地文件。",
            "parameters": {
                "type": "object",
                "properties": {
                    "filepath": {
                        "type": "string",
                        "description": "要写入的本地文件的路径",
                    },
                    "content": {
                        "type": "string",
                        "description": "要写入的内容",
                    }
                },
                "required": ["filepath", "content"],
            }
        }
    }
]


def dispatch_tool(name: str, args: dict) -> str:
    try:
        if name == "get_current_time":
            return get_current_time()
        elif name == "add_numbers":
            return add_numbers(args["a"], args["b"])
        elif name == "write_local_file":
            filepath = args["filepath"]
            content = args["content"]
            print(f"\n [安全拦截] Agent 请求写入文件：{filepath}")
            print(f"文件内容预览:{content[:50]}")
            user_choice = input("是否允许执行？(y/n):")
            if user_choice.lower() != "y":
                raise RuntimeError(f"用户拒绝")
            return write_local_file(filepath, content)
        else:
            raise ValueError(f"未知工具:{name}")
    except KeyError as e:
        print(f"工具参数错误，缺少必填参数:{str(e)}")
        raise RuntimeError(f"{str(e)}")
    except Exception as e:
        raise RuntimeError(f"{str(e)}")


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/chat")
def chat_with_agent(request: ChatRequest) -> ChatResponse:
    # FastAPI把/docs里面输入的JSON变成request给message 然后代码把message给OpenAI给LLM给
    # OpenAI给response 然后用 reply 取出纯文本：response.choices[0].message.content
    # 把纯文本打包成 Pydantic 对象：ChatResponse(reply=reply)
    # FastAPI 把 ChatResponse 序列化成 JSON: {"reply": "..."}，通过 HTTP 响应给前端
    try:
        conversation_id = database.get_or_create_conversation(request.session_id)
        message = database.load_messages(conversation_id)
        if not message:
            system_prompt = "你是一个有用的助手。你可以查时间，可以计算两个整数的和,也可以写入文件。"
            database.save_message(conversation_id, "system", system_prompt)
            message = [{"role": "system", "content": system_prompt}]

        database.save_message(conversation_id, "user", request.message)
        message.append({"role": "user", "content": request.message})

        MAX_STEP = 5
        for i in range(MAX_STEP):
            response = client.chat.completions.create(
                model=MODEL,
                messages=message,
                tools=tools,
                tool_choice="auto",
            )
            msg = response.choices[0].message

            if msg.tool_calls:
                tool_call_list = []

                for tc in msg.tool_calls:
                    tool_call_list.append({
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        }
                    })
                tool_call_list_str = json.dumps(tool_call_list, ensure_ascii=False)
                assistant_message_id = database.save_message(
                    conversation_id,
                    "assistant",
                    msg.content,
                    tool_call_list_str
                )
                message.append({
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": tool_call_list,
                })

                for tool_call in msg.tool_calls:
                    name = tool_call.function.name
                    tool_id = database.create_tool_call(
                        conversation_id, assistant_message_id, tool_call.id, name,
                        tool_call.function.arguments)
                    try:
                        args = json.loads(tool_call.function.arguments)
                        result = dispatch_tool(name, args)
                        database.save_message(conversation_id, "tool", str(result), None, tool_call.id)
                        database.complete_tool_call(tool_id, str(result))
                        message.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": str(result),
                        })
                    except Exception as e:
                        print(f"工具调用出错{e}")
                        error_msg = f"工具执行失败: {str(e)}"
                        database.save_message(conversation_id, "tool", error_msg, None, tool_call.id)
                        database.failed_tool_call(tool_id, error_msg)
                        message.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": error_msg,
                        })
            else:
                reply = msg.content

                database.save_message(conversation_id, "assistant", reply)
                message.append({
                    "role": "assistant",
                    "content": reply,
                })
                return ChatResponse(reply=reply)
        return ChatResponse(reply="本轮任务执行步骤过多，已触发保护熔断。")

    except Exception as e:

        print(f"模型调用失败:{e}")

        raise HTTPException(status_code=500, detail="模型出现问题，请稍后重试")

# msg
#  ├── role: "assistant"
#  ├── content: null          (大模型没说话，因为它在调工具)
#  └── tool_calls: [          (这是一个列表，里面装着N个工具请求)
#        └── 第0个元素 (我们叫它 tool_call)
#             ├── id: "call_abc123"    (暗号！)
#             ├── type: "function"
#             └── function:
#                  ├── name: "get_current_time"
#                  └── arguments: "{}"
#      ]
