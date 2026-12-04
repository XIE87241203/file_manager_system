from dataclasses import dataclass
from typing import Optional


@dataclass
class PhotoCategoryOverrideDBModel:
    """用途：表示单张图片的人工分类覆盖记录。"""
    file_path: str
    file_md5: str
    category: str
    person_id: Optional[int] = None
    updated_at: Optional[str] = None
