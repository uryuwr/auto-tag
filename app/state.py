from typing import List, Optional, TypedDict


class AutoTagState(TypedDict):
    """LangGraph 在各节点之间传递的共享状态。"""

    image_path: str
    image_valid: bool
    description: str
    raw_tags: List[str]
    clean_tags: List[str]
    category: str
    confidence: float
    saved: bool
    record_id: Optional[int]
    error: Optional[str]
