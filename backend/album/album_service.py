import os
from typing import List, Optional

from backend.common.file_type_enum import FileType
from backend.common.filename_sort_utils import FilenameSortUtils
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.common.utils import Utils
from backend.db.db_operations import DBOperations
from backend.db.db_constants import DBConstants
from backend.db.processor.album_favorite_processor import AlbumFavoriteProcessor
from backend.db.processor.album_user_category_processor import AlbumUserCategoryProcessor
from backend.db.processor.file_index_processor import FileIndexProcessor
from backend.file_repository.thumbnail.thumbnail_path_utils import ThumbnailPathUtils
from backend.model.album_item_result import AlbumItemResult
from backend.model.album_axis_item_result import AlbumAxisItemResult
from backend.model.album_axis_result import AlbumAxisResult
from backend.model.album_settings_result import AlbumSettingsResult
from backend.model.db.album_axis_item_db_model import AlbumAxisItemDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.cursor_pagination_result import CursorPaginationResult
from backend.model.thumbnail_usage_result import ThumbnailUsageResult
from backend.model.photo_category_counts_result import PhotoCategoryCountsResult
from backend.setting.setting_service import settingService


class AlbumService:
    """
    用途说明：相册模块业务服务类。
    职责：
        1. 查询图片/视频媒体列表（瀑布流分页 + 搜索）；
        2. 校验媒体文件并供下载/预览接口使用（缩略图生成统一由缩略图服务提供）；
        3. 读写相册设置（缩略图存储路径、全系统缩略图最大边长、新增文件自动生成缩略图、自动人脸识别与人物相似度）。
    """

    # 相册只展示图片与视频两类媒体
    MEDIA_TYPES: List[str] = [FileType.IMAGE.value, FileType.VIDEO.value]

    @staticmethod
    def get_photo_category_counts() -> PhotoCategoryCountsResult:
        """
        用途说明：获取照片分类页面人物、猫和未检出入口的有效照片数量。
        入参说明：无。
        返回值说明：PhotoCategoryCountsResult - 三个入口的照片数量。
        """
        return FileIndexProcessor.get_photo_category_counts()

    @staticmethod
    def get_album_list(limit: int, sort_by: str, order_asc: bool,
                       search_query: str, file_type: str = '', last_path: str = '',
                       anchor_path: str = '', before_path: str = '',
                       person_id: Optional[int] = None,
                       category: str = '',
                       file_types: Optional[List[str]] = None,
                       user_category_id: Optional[int] = None,
                       favorite_only: bool = False,
                       user_id: Optional[int] = None) -> CursorPaginationResult[AlbumItemResult]:
        """
        用途说明：按媒体路径游标查询相册媒体列表，并将数据库模型转换为 API 返回数据。
        入参说明：
            limit (int): 每批数量（限制在 1-500）。
            sort_by (str): 排序字段，可选 album_time、file_name、file_size。
            order_asc (bool): 是否升序。
            search_query (str): 文件名搜索关键词。
            file_type (str): 兼容旧接口的单选媒体类型，空串为全部，可选 image / video。
            last_path (str): 向下游标路径，空字符串表示首批数据。
            anchor_path (str): 定位锚点路径，从该媒体开始包含式取数。
            before_path (str): 向上锚点路径，取该媒体之前最近一批数据。
            person_id (Optional[int]): 可选人物 ID，仅返回该人物的有效照片。
            category (str): 可选照片分类，cat 表示含猫照片，undetected 表示无脸无猫照片。
            file_types (Optional[List[str]]): 多选媒体类型列表；None 表示沿用 file_type，空列表表示不返回任何媒体。
            user_category_id (Optional[int]): 可选用户分类主键，仅返回归属该分类的媒体。
            favorite_only (bool): 是否仅返回当前用户已收藏的媒体。
            user_id (Optional[int]): 当前全局用户主键，未提供时不计算收藏状态。
        返回值说明：CursorPaginationResult[AlbumItemResult] - 不包含页码的相册游标分页结果。
        """
        safe_limit: int = min(500, max(1, limit))
        target_types: List[str] = AlbumService._resolve_media_types(file_type, file_types)
        # 多选媒体类型被全部取消时直接返回空结果，避免退化为不限类型而返回其他文件
        if file_types is not None and not target_types:
            return CursorPaginationResult(
                total=0,
                list=[],
                limit=safe_limit,
                sort_by=sort_by,
                order='ASC' if order_asc else 'DESC'
            )
        favorite_user_id: Optional[int] = user_id if favorite_only and user_id is not None else None

        raw_result: CursorPaginationResult[FileIndexDBModel] = DBOperations.search_album_file_list(
            safe_limit, sort_by, order_asc, search_query, target_types,
            last_path, anchor_path, before_path, person_id=person_id, category=category,
            user_category_id=user_category_id, favorite_user_id=favorite_user_id
        )

        paths: List[str] = [item.file_path for item in raw_result.list if item.file_path]
        favorite_paths: set[str] = (
            AlbumFavoriteProcessor.get_favorite_paths(user_id, paths) if user_id is not None else set()
        )
        category_map: dict[str, int] = AlbumUserCategoryProcessor.get_category_id_map(paths)

        items: List[AlbumItemResult] = []
        for item in raw_result.list:
            media_type: str = item.file_type or ""
            items.append(AlbumItemResult(
                file_path=item.file_path,
                file_name=item.file_name or os.path.basename(item.file_path),
                filename_initial=FilenameSortUtils.get_initial(item.file_name or item.file_path),
                file_type=media_type,
                file_size=item.file_size or 0,
                thumbnail_path=item.thumbnail_path or None,
                video_duration=item.video_duration if media_type == FileType.VIDEO.value else None,
                scan_time=item.scan_time,
                file_mtime=None if item.file_mtime == DBConstants.FileIndex.NO_INFO_VALUE else item.file_mtime,
                file_exif_time=(
                    None if item.file_exif_time == DBConstants.FileIndex.NO_INFO_VALUE else item.file_exif_time
                ),
                file_location=(
                    None if item.file_location == DBConstants.FileIndex.NO_INFO_VALUE else item.file_location
                ),
                media_width=item.media_width if item.media_width and item.media_width > 0 else None,
                media_height=item.media_height if item.media_height and item.media_height > 0 else None,
                is_favorite=item.file_path in favorite_paths,
                user_category_id=category_map.get(item.file_path)
            ))

        return CursorPaginationResult(
            total=raw_result.total,
            list=items,
            limit=raw_result.limit,
            sort_by=raw_result.sort_by,
            order=raw_result.order
        )

    @staticmethod
    def _resolve_media_types(file_type: str, file_types: Optional[List[str]]) -> List[str]:
        """
        用途说明：解析单选兼容参数或多选媒体类型参数，去重并保持图片、视频的固定顺序。
        入参说明：
            file_type (str): 旧版单选媒体类型，空串为全部。
            file_types (Optional[List[str]]): 新版多选媒体类型；None 表示未提供。
        返回值说明：List[str] - 合法的媒体类型列表；空列表表示不返回任何媒体。
        """
        if file_types is None:
            if file_type == FileType.IMAGE.value:
                return [FileType.IMAGE.value]
            if file_type == FileType.VIDEO.value:
                return [FileType.VIDEO.value]
            return list(AlbumService.MEDIA_TYPES)
        selected: set[str] = {item for item in file_types if item in AlbumService.MEDIA_TYPES}
        return [item for item in AlbumService.MEDIA_TYPES if item in selected]

    @staticmethod
    def get_axis(level: str, sort_by: str, order_asc: bool,
                 search_query: str, file_type: str = '',
                 year: str = '', month: int = 0,
                 person_id: Optional[int] = None,
                 category: str = '',
                 file_types: Optional[List[str]] = None,
                 user_category_id: Optional[int] = None,
                 favorite_only: bool = False,
                 user_id: Optional[int] = None) -> AlbumAxisResult:
        """
        用途说明：获取相册年份、月份、日期或文件名首字母轴及每组首条媒体路径。
        入参说明：
            level (str): 轴层级，可选 year、month、day、initial。
            sort_by (str): 媒体排序字段，初始轴强制按文件名，时间轴强制按相册时间。
            order_asc (bool): 是否升序。
            search_query (str): 文件名搜索关键词。
            file_type (str): 兼容旧接口的单选媒体类型，空串为全部。
            year (str): 月份轴或日期轴所属年份。
            month (int): 日期轴所属月份。
            person_id (Optional[int]): 可选人物 ID，仅聚合该人物的有效照片。
            category (str): 可选照片分类，cat 表示含猫照片，undetected 表示无脸无猫照片。
            file_types (Optional[List[str]]): 多选媒体类型列表；None 表示沿用 file_type。
            user_category_id (Optional[int]): 可选用户分类主键，仅聚合归属该分类的媒体。
            favorite_only (bool): 是否仅聚合当前用户已收藏的媒体。
            user_id (Optional[int]): 当前全局用户主键。
        返回值说明：AlbumAxisResult - 轴层级与有数据的分组项列表。
        """
        target_types: List[str] = AlbumService._resolve_media_types(file_type, file_types)
        # 多选媒体类型被全部取消时轴数据也必须为空，避免统计到其他文件类型
        if file_types is not None and not target_types:
            return AlbumAxisResult(level=level, items=[])
        favorite_user_id: Optional[int] = user_id if favorite_only and user_id is not None else None

        axis_sort_by: str = 'file_name' if level == 'initial' else DBConstants.FileIndex.ALBUM_TIME_FIELD
        axis_order_asc: bool = True if level == 'initial' else order_asc
        raw_items: List[AlbumAxisItemDBModel] = DBOperations.get_album_axis(
            level, axis_sort_by, axis_order_asc, search_query, target_types, year, month,
            person_id=person_id, category=category,
            user_category_id=user_category_id, favorite_user_id=favorite_user_id
        )
        items: List[AlbumAxisItemResult] = [
            AlbumAxisItemResult(key=item.key, first_path=item.first_path, count=item.count)
            for item in raw_items
        ]
        return AlbumAxisResult(level=level, items=items)

    @staticmethod
    def get_media_file(file_path: str) -> Optional[FileIndexDBModel]:
        """
        用途说明：校验并获取可访问的媒体文件记录（仅限图片/视频、非回收站、文件真实存在）。
        入参说明：file_path (str): 媒体文件完整路径。
        返回值说明：Optional[FileIndexDBModel] - 校验通过的索引记录，失败返回 None。
        """
        if not file_path:
            return None
        file_info: Optional[FileIndexDBModel] = DBOperations.get_file_by_path(file_path)
        if file_info is None:
            return None
        if file_info.recycle_bin_time:
            return None
        if file_info.file_type not in AlbumService.MEDIA_TYPES:
            return None
        if not os.path.isfile(file_info.file_path):
            return None
        return file_info

    @staticmethod
    def get_settings() -> AlbumSettingsResult:
        """
        用途说明：获取相册设置（缩略图存储路径、实际路径、全系统缩略图最大边长、新增文件自动生成缩略图、自动人脸识别与人物相似度）。
        入参说明：无
        返回值说明：AlbumSettingsResult - 相册设置数据。
        """
        thumbnail_size: int = settingService.get_album_thumbnail_size()
        face_similarity_threshold: float = settingService.get_album_face_similarity_threshold()
        auto_thumbnail_generation: bool = settingService.get_config().album.auto_thumbnail_generation
        if not isinstance(auto_thumbnail_generation, bool):
            auto_thumbnail_generation = False
        auto_face_recognition: bool = settingService.get_config().album.auto_face_recognition
        if not isinstance(auto_face_recognition, bool):
            auto_face_recognition = False
        return AlbumSettingsResult(
            thumbnail_dir=ThumbnailPathUtils.get_configured_dir(),
            thumbnail_dir_effective=ThumbnailPathUtils.get_thumbnail_dir(),
            thumbnail_size=thumbnail_size,
            auto_thumbnail_generation=auto_thumbnail_generation,
            auto_face_recognition=auto_face_recognition,
            face_similarity_threshold=face_similarity_threshold
        )

    @staticmethod
    def get_thumbnail_usage() -> ThumbnailUsageResult:
        """
        用途说明：统计当前配置的缩略图目录占用大小，仅遍历文件元数据，不读取文件内容。
        入参说明：无
        返回值说明：ThumbnailUsageResult - 缩略图目录中普通文件的总字节数；目录不存在时返回 0。
        """
        result: ThumbnailUsageResult = ThumbnailUsageResult()
        thumbnail_dir: str = ThumbnailPathUtils.get_thumbnail_dir()
        if not os.path.isdir(thumbnail_dir):
            return result

        pending_dirs: List[str] = [thumbnail_dir]
        while pending_dirs:
            current_dir: str = pending_dirs.pop()
            try:
                with os.scandir(current_dir) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                pending_dirs.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                result.size_bytes += entry.stat().st_size
                        except OSError as e:
                            LogUtils.error(t('album_thumbnail_usage_error', error=str(e)))
            except OSError as e:
                LogUtils.error(t('album_thumbnail_usage_error', error=str(e)))

        return result

    @staticmethod
    def update_settings(thumbnail_dir: str, operator_name: str,
                        thumbnail_size: Optional[int] = None,
                        auto_thumbnail_generation: Optional[bool] = None,
                        auto_face_recognition: Optional[bool] = None,
                        face_similarity_threshold: Optional[float] = None) -> Optional[AlbumSettingsResult]:
        """
        用途说明：更新缩略图存储路径、全系统缩略图最大边长、新增文件自动生成缩略图、自动人脸识别与人物相似度，并确保目录可用。
        入参说明：
            thumbnail_dir (str): 用户输入的路径（相对 data 目录或绝对路径），空值使用默认 thumb。
            operator_name (str): 操作人用户名，用于日志。
            thumbnail_size (Optional[int]): 全系统缩略图最大边长（像素），None 表示不修改；仅接受正整数。
            auto_thumbnail_generation (Optional[bool]): 新增文件自动生成缩略图开关，None 表示不修改；仅接受布尔值。
            auto_face_recognition (Optional[bool]): 自动识别新增图片开关，None 表示不修改；仅接受布尔值。
            face_similarity_threshold (Optional[float]): 人物自动匹配余弦相似度，None 表示不修改；仅接受 0.10 到 1.00 的有限数字。
        返回值说明：Optional[AlbumSettingsResult] - 更新后的设置，失败返回 None。
        """
        if thumbnail_size is not None and (
                isinstance(thumbnail_size, bool) or not isinstance(thumbnail_size, int) or thumbnail_size <= 0):
            LogUtils.error(t('album_thumbnail_size_invalid', value=thumbnail_size))
            return None
        if auto_thumbnail_generation is not None and not isinstance(auto_thumbnail_generation, bool):
            LogUtils.error(t('album_auto_thumbnail_generation_invalid', value=auto_thumbnail_generation))
            return None
        if auto_face_recognition is not None and not isinstance(auto_face_recognition, bool):
            LogUtils.error(t('album_auto_face_recognition_invalid', value=auto_face_recognition))
            return None
        if face_similarity_threshold is not None \
                and not settingService.is_valid_face_similarity_threshold(face_similarity_threshold):
            LogUtils.error(t('album_face_similarity_threshold_invalid', value=face_similarity_threshold))
            return None

        raw_value: str = (thumbnail_dir or "").strip() or ThumbnailPathUtils.DEFAULT_DIR_NAME
        candidate_dir: str = (
            os.path.abspath(raw_value)
            if os.path.isabs(raw_value)
            else os.path.abspath(os.path.join(Utils.get_runtime_path(), raw_value))
        )

        try:
            os.makedirs(candidate_dir, exist_ok=True)
            if not os.path.isdir(candidate_dir):
                LogUtils.error(t('album_thumbnail_dir_invalid', path=raw_value))
                return None
        except Exception as e:
            LogUtils.error(t('album_thumbnail_dir_create_failed', path=raw_value, error=str(e)))
            return None

        # 通过统一设置服务持久化存储路径、全系统缩略图尺寸、自动生成开关与人物相似度
        album_settings: dict = {"thumbnail_dir": raw_value}
        if thumbnail_size is not None:
            album_settings["thumbnail_size"] = thumbnail_size
        if auto_thumbnail_generation is not None:
            album_settings["auto_thumbnail_generation"] = auto_thumbnail_generation
        if auto_face_recognition is not None:
            album_settings["auto_face_recognition"] = auto_face_recognition
        if face_similarity_threshold is not None:
            album_settings["face_similarity_threshold"] = float(face_similarity_threshold)
        updated: bool = settingService.update_settings(
            {"album": album_settings}, operator_name
        )
        if not updated:
            LogUtils.error(t('album_settings_update_failed_log', user=operator_name))
            return None

        LogUtils.info(t('album_settings_updated_log', user=operator_name, path=candidate_dir))
        return AlbumService.get_settings()