from dataclasses import dataclass
from typing import Optional


@dataclass
class FacePersonAssignmentDBModel:
    """
    用途说明：对应 face_person_assignments 表，记录单张人脸的人物归属、相似度和来源。
    字段说明：source 为 auto 或 manual；face_id 是主键，保证一张脸只属于一个人物。
    """
    face_id: int
    person_id: int
    score: float = 0.0
    source: str = 'auto'
    assigned_at: Optional[str] = None
