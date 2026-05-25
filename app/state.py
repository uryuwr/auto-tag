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
    # Human-in-the-loop 审核字段
    human_approved: Optional[bool]  # None=待审核, True=批准, False=拒绝
    human_feedback: Optional[str]  # 用户反馈信息
    retry_count: int  # 重试次数
