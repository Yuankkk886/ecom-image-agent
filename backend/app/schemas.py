"""接口数据结构定义。"""
from typing import List, Optional

from pydantic import BaseModel


class GenerateResponse(BaseModel):
    task_id: str
    status: str = "pending"


class TaskResult(BaseModel):
    task_id: str
    status: str  # pending / running / done / failed / not_found
    message: Optional[str] = None
    images: List[str] = []


class KbTemplateUpdate(BaseModel):
    filename: str
    content: str
    content_type: str = ""
