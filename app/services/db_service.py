import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import get_settings


def get_connection():
    """创建数据库连接；如果 data 目录不存在，则自动创建。"""
    settings = get_settings()
    db_path = Path(settings.database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(db_path))


def init_db(conn):
    """初始化数据库表，重复执行也不会破坏已有数据。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS image_tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path TEXT NOT NULL,
            description TEXT NOT NULL,
            tags TEXT NOT NULL,
            category TEXT NOT NULL,
            confidence REAL NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def save_tag_result(state):
    """保存一次图片打标结果，返回新记录 ID。"""
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection() as conn:
        init_db(conn)
        cursor = conn.execute(
            """
            INSERT INTO image_tags (
                image_path,
                description,
                tags,
                category,
                confidence,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                state["image_path"],
                state.get("description", ""),
                json.dumps(state.get("clean_tags", []), ensure_ascii=False),
                state.get("category", ""),
                float(state.get("confidence", 0.0)),
                created_at,
            ),
        )
        conn.commit()
        return cursor.lastrowid
