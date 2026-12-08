from dataclasses import dataclass
from typing import Optional


@dataclass
class AlbumUserCategoryDBModel:
    """
    用途：相册用户自定义分类数据库模型，与 album_user_categories 表列一一对应。
    """
    id: Optional[int] = None
    name: str = ''
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
