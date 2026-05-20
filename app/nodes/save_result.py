from app.services.db_service import save_tag_result


def save_result_node(state):
    """将最终打标结果写入 SQLite 数据库。"""
    try:
        record_id = save_tag_result(state)
    except Exception as exc:
        return {
            "saved": False,
            "record_id": None,
            "error": "结果入库失败：{}".format(exc),
        }

    return {
        "saved": True,
        "record_id": record_id,
        "error": None,
    }
