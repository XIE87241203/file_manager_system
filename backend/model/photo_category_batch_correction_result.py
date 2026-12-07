from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class PhotoCategoryBatchCorrectionResult:
    """用途：表示多张照片人工分类纠错后的批量返回结果。"""
    updated_count: int
    skipped_count: int
    category: str
    person_id: Optional[int]
    display_name: Optional[str]
    updated_paths: List[str] = field(default_factory=list)
