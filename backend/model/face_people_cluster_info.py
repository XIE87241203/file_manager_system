from dataclasses import dataclass


@dataclass
class FacePeopleClusterInfo:
    """
    用途说明：描述一次旧未分配人脸补分组的结果，仅供服务内部和集成测试使用。
    """
    processed_faces: int = 0
    has_more: bool = False
