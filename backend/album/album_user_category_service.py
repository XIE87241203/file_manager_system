from typing import Dict, List, Optional

from backend.album.album_service import AlbumService
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.db.processor.album_favorite_processor import AlbumFavoriteProcessor
from backend.db.processor.album_user_category_processor import AlbumUserCategoryProcessor
from backend.model.album_user_category_result import (
    AlbumFavoriteResult,
    AlbumUserCategoryAssignResult,
    AlbumUserCategoryListResult,
    AlbumUserCategoryResult,
)
from backend.model.db.album_user_category_db_model import AlbumUserCategoryDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel


class AlbumUserCategoryService:
    """
    用途说明：相册用户分类与用户收藏的业务服务类。
    职责：
        1. 维护当前仓库的用户自定义分类（新增、重命名、删除）；
        2. 为媒体批量设置或移出唯一分类；
        3. 维护按全局用户独立的媒体收藏状态。
    """

    @staticmethod
    def normalize_name(name: str) -> str:
        """
        用途说明：去除分类名称首尾空白，供路由校验空值与长度。
        入参说明：name (str) - 用户输入的分类名称。
        返回值说明：str - 去空白后的分类名称。
        """
        return (name or '').strip()

    @staticmethod
    def list_categories() -> AlbumUserCategoryListResult:
        """
        用途说明：读取当前仓库的全部分类，并附带每个分类下的有效媒体数量。
        入参说明：无
        返回值说明：AlbumUserCategoryListResult - 分类列表；无分类时 items 为空。
        """
        counts: Dict[int, int] = AlbumUserCategoryProcessor.count_media_by_category()
        items: List[AlbumUserCategoryResult] = [
            AlbumUserCategoryResult(
                id=int(category.id or 0),
                name=category.name,
                photo_count=counts.get(int(category.id or 0), 0)
            )
            for category in AlbumUserCategoryProcessor.list_categories()
        ]
        return AlbumUserCategoryListResult(items=items)

    @staticmethod
    def get_category(category_id: int) -> Optional[AlbumUserCategoryResult]:
        """
        用途说明：读取单个分类及其实时媒体数量。
        入参说明：category_id (int) - 分类主键。
        返回值说明：Optional[AlbumUserCategoryResult] - 分类结果，不存在时返回 None。
        """
        category: Optional[AlbumUserCategoryDBModel] = AlbumUserCategoryProcessor.get_category(category_id)
        if category is None:
            return None
        count: int = AlbumUserCategoryProcessor.count_media_by_category().get(category_id, 0)
        return AlbumUserCategoryResult(id=int(category.id or 0), name=category.name, photo_count=count)

    @staticmethod
    def is_name_taken(name: str, exclude_category_id: Optional[int] = None) -> bool:
        """
        用途说明：判断分类名称是否已被占用，重名校验不区分大小写。
        入参说明：
            name (str) - 已去空白的分类名称。
            exclude_category_id (Optional[int]) - 重命名时排除自身主键。
        返回值说明：bool - 名称已存在返回 True。
        """
        existing: Optional[AlbumUserCategoryDBModel] = AlbumUserCategoryProcessor.get_category_by_name(name)
        if existing is None:
            return False
        return exclude_category_id is None or int(existing.id or 0) != exclude_category_id

    @staticmethod
    def create_category(name: str) -> Optional[AlbumUserCategoryResult]:
        """
        用途说明：创建用户分类，并返回带媒体数量的结果。
        入参说明：name (str) - 已通过必填、长度和重名校验的分类名称。
        返回值说明：Optional[AlbumUserCategoryResult] - 创建成功返回分类；写入失败返回 None。
        """
        category: Optional[AlbumUserCategoryDBModel] = AlbumUserCategoryProcessor.create_category(name)
        if category is None:
            return None
        return AlbumUserCategoryResult(id=int(category.id or 0), name=category.name, photo_count=0)

    @staticmethod
    def rename_category(category_id: int, name: str) -> Optional[AlbumUserCategoryResult]:
        """
        用途说明：重命名用户分类，并返回更新后的分类信息。
        入参说明：
            category_id (int) - 分类主键。
            name (str) - 已通过必填、长度和重名校验的新名称。
        返回值说明：Optional[AlbumUserCategoryResult] - 更新成功返回分类；不存在或写入失败返回 None。
        """
        if not AlbumUserCategoryProcessor.rename_category(category_id, name):
            return None
        return AlbumUserCategoryService.get_category(category_id)

    @staticmethod
    def delete_category(category_id: int) -> bool:
        """
        用途说明：删除用户分类及其媒体归属，不删除任何媒体文件、收藏或人脸数据。
        入参说明：category_id (int) - 分类主键。
        返回值说明：bool - 分类最终不存在返回 True；删除异常时抛出。
        """
        AlbumUserCategoryProcessor.delete_category(category_id)
        return AlbumUserCategoryProcessor.get_category(category_id) is None

    @staticmethod
    def assign_category(file_paths: List[str], category_id: Optional[int]) -> AlbumUserCategoryAssignResult:
        """
        用途说明：为选中媒体设置唯一分类；category_id 为空时表示移出分类。
        入参说明：
            file_paths (List[str]) - 媒体完整路径列表。
            category_id (Optional[int]) - 目标分类主键，None 表示移出分类。
        返回值说明：AlbumUserCategoryAssignResult - 实际写入或移除的媒体数量与路径。
        """
        unique_paths: List[str] = list(dict.fromkeys(path for path in file_paths if path))
        if category_id is None:
            before: Dict[str, int] = AlbumUserCategoryProcessor.get_category_id_map(unique_paths)
            removed: int = AlbumUserCategoryProcessor.remove_category(unique_paths)
            removed_paths: List[str] = [path for path in unique_paths if path in before]
            LogUtils.info(t('album_user_category_remove_log', count=removed))
            return AlbumUserCategoryAssignResult(
                updated_count=0,
                removed_count=removed,
                updated_paths=removed_paths
            )

        updated: int = AlbumUserCategoryProcessor.assign_category(unique_paths, category_id)
        category_map: Dict[str, int] = AlbumUserCategoryProcessor.get_category_id_map(unique_paths)
        updated_paths: List[str] = [path for path in unique_paths if category_map.get(path) == category_id]
        category: Optional[AlbumUserCategoryDBModel] = AlbumUserCategoryProcessor.get_category(category_id)
        LogUtils.info(t('album_user_category_assign_log', category_id=category_id, count=updated))
        return AlbumUserCategoryAssignResult(
            category_id=category_id,
            category_name=category.name if category else '',
            updated_count=updated,
            removed_count=0,
            updated_paths=updated_paths
        )

    @staticmethod
    def set_favorite(user_id: int, file_path: str, favorite: bool) -> Optional[AlbumFavoriteResult]:
        """
        用途说明：为指定用户收藏或取消收藏一张有效媒体。
        入参说明：
            user_id (int) - 全局用户主键。
            file_path (str) - 媒体完整路径。
            favorite (bool) - True 表示收藏，False 表示取消收藏。
        返回值说明：Optional[AlbumFavoriteResult] - 变更结果；媒体不存在、已回收或非图片视频时返回 None。
        """
        file_info: Optional[FileIndexDBModel] = AlbumService.get_media_file(file_path)
        if file_info is None:
            return None
        if favorite:
            AlbumFavoriteProcessor.add_favorite(user_id, file_info.file_path, file_info.file_md5 or '')
        else:
            AlbumFavoriteProcessor.remove_favorite(user_id, file_info.file_path)
        LogUtils.info(t(
            'album_favorite_toggle_log',
            user_id=user_id,
            path=file_info.file_path,
            favorite=favorite
        ))
        return AlbumFavoriteResult(file_path=file_info.file_path, is_favorite=favorite)
