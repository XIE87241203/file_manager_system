from dataclasses import dataclass
from typing import Optional


@dataclass
class FacePersonDBModel:
    """
    用途说明：对应 face_people 表，保存人物名称、归一化质心及全部已分配人脸样本统计。
    字段说明：photo_count、face_count、face_ratio 和头像字段来自有效照片聚合查询，不属于人物表物理列。
    """
    id: Optional[int] = None
    name: Optional[str] = None
    centroid: Optional[bytes] = None
    sample_count: int = 0
    is_confirmed: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    photo_count: int = 0
    face_count: int = 0
    face_ratio: float = 0.0
    avatar_face_id: Optional[int] = None
    avatar_file_path: Optional[str] = None
    bbox_x: float = 0.0
    bbox_y: float = 0.0
    bbox_width: float = 0.0
    bbox_height: float = 0.0
    media_width: Optional[int] = None
    media_height: Optional[int] = None
