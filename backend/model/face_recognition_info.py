from dataclasses import dataclass, field
from typing import List

from backend.model.db.face_embedding_db_model import FaceEmbeddingDBModel


@dataclass
class FaceRecognitionInfo:
    """
    用途说明：保存单张图片一次识别得到的人脸特征与猫分类数量。
    字段说明：
        faces: 通过质量与非人物过滤后的人脸列表。
        cat_count: NanoDet 检测到的猫目标数量，用于照片分类。
    """

    faces: List[FaceEmbeddingDBModel] = field(default_factory=list)
    cat_count: int = 0


@dataclass
class FaceCopyInfo:
    """
    用途说明：保存同 MD5 图片继承结果，避免重复执行模型推理。
    字段说明：
        face_count: 从模板副本继承的人脸数量。
        cat_count: 从模板副本继承的猫目标数量。
    """

    face_count: int = 0
    cat_count: int = 0
