from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class AlbumUserCategoryResult:
    """
    用途：相册用户自定义分类的 API 返回数据类。
    """
    id: int = 0                 # 分类主键
    name: str = ''              # 分类名称
    photo_count: int = 0        # 当前仓库中归属该分类的有效媒体数量


@dataclass
class AlbumUserCategoryListResult:
    """
    用途：相册用户自定义分类列表的 API 返回数据类。
    """
    items: List[AlbumUserCategoryResult] = field(default_factory=list)


@dataclass
class AlbumUserCategoryAssignResult:
    """
    用途：媒体批量加入或移出用户分类后的结果数据类。
    """
    category_id: Optional[int] = None    # 目标分类主键，移出分类时为空
    category_name: str = ''              # 目标分类名称，移出分类时为空
    updated_count: int = 0               # 实际写入分类归属的媒体数量
    removed_count: int = 0               # 实际移出分类归属的媒体数量
    updated_paths: List[str] = field(default_factory=list)  # 受影响媒体路径


@dataclass
class AlbumFavoriteResult:
    """
    用途：单张媒体收藏状态变更后的结果数据类。
    """
    file_path: str = ''          # 媒体完整路径
    is_favorite: bool = False    # 变更后当前用户是否已收藏
