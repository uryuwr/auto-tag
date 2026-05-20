from typing import List

from pydantic import BaseModel, Field


class ImageAnalysisResult(BaseModel):
    """大模型返回的结构化图片分析结果。"""

    description: str = Field(default="", description="图片内容描述")
    tags: List[str] = Field(default_factory=list, description="图片标签")
    category: str = Field(default="", description="图片分类")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0, description="置信度")
