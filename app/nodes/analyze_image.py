import asyncio

from app.services.llm_service import analyze_image


ANALYZE_IMAGE_TIMEOUT_SECONDS = 60
ANALYZE_IMAGE_MAX_ATTEMPTS = 3


async def analyze_image_node(state):
    """调用多模态模型识别图片，得到描述、标签、分类和置信度。"""
    image_path = state["image_path"]
    print(f"\n[节点] 开始分析图片: {image_path}")
    print("[状态] 正在调用 AI 大模型，单次尝试超时时间为 60 秒...")

    # 当前 OpenAI/OpenRouter SDK 调用是同步阻塞的；用 to_thread 包一层，
    # 让 LangGraph 的 async timeout 能管理这个节点的单次尝试时间。
    result = await asyncio.to_thread(analyze_image, image_path)
    print(f"[成功] 模型分析完成")
    print(f"  - 描述: {result.description[:50]}..." if len(result.description) > 50 else f"  - 描述: {result.description}")
    print(f"  - 标签: {result.tags}")
    print(f"  - 分类: {result.category}")
    print(f"  - 置信度: {result.confidence}")

    return {
        "description": result.description,
        "raw_tags": result.tags,
        "category": result.category,
        "confidence": result.confidence,
        "error": None,
    }


def build_analyze_image_error(exc, retry_exhausted=False):
    if retry_exhausted:
        error = "图片识别失败，已重试 3 次：{}".format(exc)
    else:
        error = "图片识别失败：{}".format(exc)

    return {
        "description": "",
        "raw_tags": [],
        "category": "",
        "confidence": 0.0,
        "error": error,
    }
