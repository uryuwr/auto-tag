import re


STOP_TAGS = {
    "图片",
    "照片",
    "图像",
    "内容",
    "背景",
    "物体",
    "东西",
    "场景",
}

TAG_ALIASES = {
    "建筑物": "建筑",
    "高楼建筑": "建筑",
    "夜晚": "夜景",
    "灯 光": "灯光",
    "人物": "人像",
}


def normalize_tag(tag):
    """把单个标签整理成统一格式。"""
    tag = str(tag).strip()
    tag = re.sub(r"\s+", "", tag)
    tag = tag.strip("，,。.;；、#")
    return TAG_ALIASES.get(tag, tag)


def clean_tags(tags, max_count=8):
    """清洗标签：去空、去重、去泛化词、统一近义词，并限制数量。"""
    cleaned = []
    seen = set()

    for raw_tag in tags:
        tag = normalize_tag(raw_tag)
        if not tag or tag in STOP_TAGS:
            continue
        if tag in seen:
            continue

        cleaned.append(tag)
        seen.add(tag)

        if len(cleaned) >= max_count:
            break

    return cleaned


def clean_tags_node(state):
    """把大模型原始标签转换为更适合搜索和入库的标签。"""
    return {
        "clean_tags": clean_tags(state.get("raw_tags", [])),
        "error": None,
    }
