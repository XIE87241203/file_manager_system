from dataclasses import dataclass


@dataclass
class PhotoCategoryCountsResult:
    """
    用途说明：表示照片分类页面三个入口当前包含的有效照片数量。
    入参说明：person_photo_count、cat_photo_count、undetected_photo_count 分别为人物、猫和未检出分类照片数。
    返回值说明：无。
    """

    person_photo_count: int = 0
    cat_photo_count: int = 0
    undetected_photo_count: int = 0
