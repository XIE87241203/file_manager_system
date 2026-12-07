from dataclasses import dataclass
from typing import List, Optional


@dataclass
class FacePeoplePageResult:
    """
    用途说明：人物游标分页结果，并说明本次请求后是否仍有旧脸等待补分组。
    字段说明：cluster_pending 为 true 时，前端可继续加载以推进后续有限批次。
    """
    total: int
    list: List['FacePersonResult']
    limit: int
    sort_by: str
    order: str
    cluster_pending: bool = False


@dataclass
class FacePersonResult:
    """
    用途说明：人物列表、人物详情和重命名接口的统一返回结构。
    字段说明：name 保存用户名称，空值时 display_name 使用本地化的“人物+ID”。
    """
    id: int
    name: Optional[str]
    display_name: str
    photo_count: int
    face_count: int
    is_confirmed: bool
    avatar_face_id: Optional[int]
    avatar_file_path: Optional[str]
    bbox_x: float
    bbox_y: float
    bbox_width: float
    bbox_height: float
    media_width: Optional[int]
    media_height: Optional[int]


@dataclass
class FacePeopleBatchRenameResult:
    """
    用途说明：多选人物分类批量重命名或合并后的统一返回结构。
    字段说明：person 为最终保留的人物；merged_ids 为被合并并删除的源人物 ID 列表。
    """
    person: FacePersonResult
    merged_ids: List[int]


@dataclass
class FacePersonCorrectionResult:
    """
    用途说明：人脸纠错接口的返回结构。
    字段说明：display_name 为纠错后目标人物的当前显示名称。
    """
    face_id: int
    person_id: int
    display_name: str


@dataclass
class FaceFileResult:
    """
    用途说明：单张有效图片的人脸详情返回结构。
    字段说明：person_id 与 person_name 在旧脸尚未分配时为空，bbox 为原图像素坐标。
    """
    file_path: str
    faces: list['FaceFileFaceResult']
    category: Optional[str] = None
    person_id: Optional[int] = None
    display_name: Optional[str] = None


@dataclass
class FaceFileFaceResult:
    """
    用途说明：图片中的单张人脸及其人物归属信息。
    字段说明：person_name 仅保存用户名称，未命名时为空，由前端按当前语言生成默认名称。
    """
    id: int
    face_index: int
    person_id: Optional[int]
    person_name: Optional[str]
    bbox_x: float
    bbox_y: float
    bbox_width: float
    bbox_height: float
    confidence: float
