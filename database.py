import sqlite3
from pathlib import Path
import json
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
DB_FILE = BASE_DIR / "test_agent.db"


def get_connection():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute('''CREATE TABLE IF NOT EXISTS conversation (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL UNIQUE,
                created_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_time DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            ''')

        cursor.execute('''CREATE TABLE IF NOT EXISTS message (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversation (id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN('user','system','assistant','tool')),  
                content TEXT,
                created_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                tool_call_json TEXT,
                tool_call_id TEXT
            )
            ''')

        cursor.execute('''CREATE TABLE IF NOT EXISTS tool_calls (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL REFERENCES conversation (id) ON DELETE CASCADE,
                assistant_message_id INTEGER NOT NULL REFERENCES message (id) ON DELETE CASCADE,
                provider_call_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                arguments_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN('success','failed','cancelled','running','pending')) DEFAULT 'pending',
                errors_text TEXT,
                result TEXT,
                created_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                finished_time DATETIME
            )   
            ''')

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_message_conv ON message(conversation_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tool_conv ON tool_calls(conversation_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tool_assistant ON tool_calls(assistant_message_id)")
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_tool_provider ON tool_calls(conversation_id, provider_call_id)")
        conn.commit()
        print(" 数据库 建表成功！")

    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误:{e}")
    finally:
        if conn is not None:
            conn.close()


def get_or_create_conversation(session_id: str):
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        check_session_id = cursor.execute(
            """
            SELECT id FROM conversation 
            WHERE session_id = ?
            """,
            (session_id,)
        ).fetchone()
        if check_session_id is None:
            cursor.execute(
                """
                INSERT INTO conversation (session_id)
                VALUES (?)
                """,
                (session_id,)
            )
            conversation_id = cursor.lastrowid
            conn.commit()
            return conversation_id
        else:
            conversation_id = check_session_id[0]
            return conversation_id
    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误:{e}")
    finally:
        if conn is not None:
            conn.close()


def save_message(conversation_id: int, role: str, content: str | None = None, tool_call_json: str | None = None,
                 tool_call_id: str | None = None) -> int:
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO message 
            (
                conversation_id,
                role,
                content,
                tool_call_json,
                tool_call_id
            )
            VALUES (?,?,?,?,?)    
            ''',
            (conversation_id, role, content, tool_call_json, tool_call_id),
        )
        message_id = cursor.lastrowid
        conn.commit()
        return message_id
    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()


def load_messages(conversation_id: int) -> list:
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        rows = cursor.execute(
            """
            SELECT role,content,tool_call_json,tool_call_id
            FROM message 
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (conversation_id,)
        ).fetchall()
        history = []
        for row in rows:
            role, content, tool_call_json, tool_call_id = row
            msg = {"role": role, "content": content}
            if tool_call_json:
                msg["tool_calls"] = json.loads(tool_call_json)
            if tool_call_id:
                msg["tool_call_id"] = tool_call_id
            history.append(msg)
        return history
    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()


def create_tool_call(conversation_id: int, assistant_message_id: int, provider_call_id: str, tool_name: str,
                     arguments_json: str) -> int:
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO tool_calls
            (
            conversation_id,
            assistant_message_id,
            provider_call_id,
            tool_name,
            arguments_json,
            status
            )
            VALUES (?,?,?,?,?,'pending')
            """,
            (conversation_id, assistant_message_id, provider_call_id, tool_name, arguments_json)
        )
        conn.commit()
        return cursor.lastrowid
    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()

def complete_tool_call(id:int,result:str):
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE tool_calls
            SET status = 'success',
            result = ?,
            finished_time = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (result,id)
        )
        if cursor.rowcount != 1:
            raise RuntimeError("更新失败，根本没找到这条数据！")
        else:
            conn.commit()
            return
    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()


def failed_tool_call(id: int, errors_text: str):
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE tool_calls
            SET status = 'failed',
            errors_text = ?,
            finished_time = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (errors_text,id)
        )
        if cursor.rowcount != 1:
            raise RuntimeError("更新失败，根本没找到这条数据！")
        else:
            conn.commit()
            return

    except Exception as e:
        if conn is not None:
            conn.rollback()
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()

def get_tool_call(id: int):
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        row=cursor.execute(
            """
            SELECT provider_call_id,
            tool_name,
            arguments_json,
            status,
            result,
            errors_text,
            finished_time
            FROM tool_calls
            WHERE id = ?
            """,
            (id,)
        ).fetchone()
        return row
    except Exception as e:
        raise RuntimeError(f"数据库错误{e}")
    finally:
        if conn is not None:
            conn.close()