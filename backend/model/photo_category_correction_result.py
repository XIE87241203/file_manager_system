from dataclasses import dataclass
from typing import Optional


@dataclass
class PhotoCategoryCorrectionResult:
    """用途：表示照片人工分类纠错后的返回结果。"""
    file_path: str
    category: str
    person_id: Optional[int]
    display_name: Optional[str]
