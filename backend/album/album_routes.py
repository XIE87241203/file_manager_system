import os
from dataclasses import asdict
from io import BytesIO
from typing import Any, List, Optional, Tuple

from flask import Blueprint, request, send_file

from backend.album.album_service import AlbumService
from backend.album.album_user_category_service import AlbumUserCategoryService
from backend.album.face_service import FaceService
from backend.album.face_people_service import FacePeopleService
from backend.auth.auth_middleware import admin_required, token_required
from backend.common.file_type_enum import FileType
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.common.repo_context import get_current_repo_id, set_current_repo_id
from backend.common.response import success_response, error_response
from backend.db.db_constants import DBConstants
from backend.file_repository.thumbnail.thumbnail_service import ThumbnailService
from backend.setting.setting_service import settingService
from backend.model.album_axis_result import AlbumAxisResult
from backend.model.album_settings_result import AlbumSettingsResult
from backend.model.album_user_category_result import (
    AlbumFavoriteResult,
    AlbumUserCategoryAssignResult,
    AlbumUserCategoryListResult,
    AlbumUserCategoryResult,
)
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.db.user_db_model import UserDBModel
from backend.model.face_index_result import FaceTaskStatusResult
from backend.model.face_person_result import (
    FaceFileResult,
    FacePeopleBatchRenameResult,
    FacePeoplePageResult,
    FacePersonCorrectionResult,
    FacePersonResult,
)
from backend.model.photo_category_correction_result import PhotoCategoryCorrectionResult
from backend.model.photo_category_batch_correction_result import PhotoCategoryBatchCorrectionResult
from backend.model.photo_category_counts_result import PhotoCategoryCountsResult
from backend.model.thumbnail_dispatch_result import ThumbnailDispatchResult
from backend.model.thumbnail_usage_result import ThumbnailUsageResult
from backend.model.cursor_pagination_result import CursorPaginationResult
from backend.user.user_service import userService


# 创建相册模块蓝图
album_bp = Blueprint('album', __name__)


def _get_current_user() -> str:
    """
    用途说明：从当前请求上下文中获取登录用户名。
    入参说明：无
    返回值说明：str - 当前用户名，缺失时返回 Unknown。
    """
    return getattr(request, 'username', 'Unknown')


def _get_current_user_id() -> Optional[int]:
    """
    用途说明：把当前登录用户名转换为全局用户主键，供收藏等按用户独立的数据使用。
    入参说明：无
    返回值说明：Optional[int] - 用户主键；用户不存在或未登录时返回 None。
    """
    user: Optional[UserDBModel] = userService.get_user_by_username(_get_current_user())
    return int(user.id) if user and user.id else None


def _apply_repo_id_from_query() -> None:
    """
    用途说明：为 <img>/<video> 等无法携带请求头的 GET 请求补充仓库上下文（通过 URL 参数 repo_id）。
    入参说明：无（读取 Query 参数 repo_id）
    返回值说明：无
    """
    repo_id_str: str = request.args.get('repo_id', default='')
    if not repo_id_str:
        return
    try:
        set_current_repo_id(int(repo_id_str))
    except (ValueError, TypeError):
        # 非法仓库 ID 时保持中间件注入的默认仓库上下文
        pass


def _parse_positive_int(raw_value: Optional[str]) -> Optional[int]:
    """
    用途说明：把查询参数解析为正整数，拒绝布尔语义、零、负数和非数字文本。
    入参说明：raw_value - 请求参数字符串；None 表示未提供。
    返回值说明：Optional[int] - 正整数；未提供或非法时返回 None。
    """
    if raw_value is None:
        return None
    try:
        value: int = int(raw_value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _can_manage_face_people() -> bool:
    """
    用途说明：判断当前登录用户是否为系统管理员或当前仓库管理员。
    入参说明：无，用户名和仓库 ID 来自当前请求上下文。
    返回值说明：bool - 允许重命名或纠错时返回 True，普通成员返回 False。
    """
    username: str = _get_current_user()
    return userService.is_admin(username) or userService.get_repo_permission(
        username, get_current_repo_id()
    ) == DBConstants.UserRepositoryPermission.PERMISSION_ADMIN


def _can_manage_album_categories() -> bool:
    """
    用途说明：判断当前登录用户是否可新增、重命名或删除相册用户分类。
    入参说明：无，用户名和仓库 ID 来自当前请求上下文。
    返回值说明：bool - 系统管理员或仓库管理员返回 True，普通成员返回 False。
    """
    username: str = _get_current_user()
    return userService.is_admin(username) or userService.get_repo_permission(
        username, get_current_repo_id()
    ) == DBConstants.UserRepositoryPermission.PERMISSION_ADMIN


def _parse_file_types() -> Optional[List[str]]:
    """
    用途说明：解析媒体类型多选参数，支持重复参数与逗号分隔格式。
    入参说明：无（读取 Query 参数 file_types）
    返回值说明：Optional[List[str]] - None 表示未提供该参数；空列表表示已提供但未勾选任何类型。
    """
    raw_values: List[str] = request.args.getlist('file_types')
    if not raw_values:
        if 'file_types' not in request.args:
            return None
        raw_values = request.args.get('file_types', default='').split(',')
    items: List[str] = []
    for raw in raw_values:
        for item in raw.split(','):
            value: str = item.strip()
            if value in AlbumService.MEDIA_TYPES and value not in items:
                items.append(value)
    return items


def _validate_album_category_name(name: str) -> str:
    """
    用途说明：校验去空白后的相册分类名称是否满足必填和长度限制。
    入参说明：name (str) - 已去空白的分类名称。
    返回值说明：str - 校验通过返回空字符串，否则返回可直接展示的错误提示。
    """
    if not name:
        return t('album_user_category_name_required')
    if len(name) > DBConstants.AlbumUserCategory.NAME_MAX_LENGTH:
        return t(
            'album_user_category_name_too_long',
            max_length=DBConstants.AlbumUserCategory.NAME_MAX_LENGTH
        )
    return ''


@album_bp.route('/list', methods=['GET'])
@token_required
def list_album_media() -> Tuple[Any, int]:
    """
    用途说明：按媒体路径游标或锚点获取相册媒体列表（图片/视频），支持文件名搜索与排序。
    入参说明（Query）：
        limit (int): 每批数量，默认 50，最大 500。
        last_path (str): 向下游标路径，传入上一条已加载媒体的完整路径；空字符串表示首批数据。
        anchor_path (str): 定位锚点路径，从该媒体开始包含式取数。
        before_path (str): 向上锚点路径，获取该媒体之前最近一批数据。
        sort_by (str): 排序字段，默认 album_time（EXIF 优先、文件修改时间兜底，供时间轴分组）。
        order_asc (bool): 是否升序，默认 false。
        search (str): 文件名搜索关键词。
        file_type (str): 兼容旧接口的媒体类型筛选，空串为全部，可选 image（仅图片）/ video（仅视频）。
        file_types (str): 媒体类型多选，逗号分隔，例如 image,video；参数缺失时沿用 file_type，空值表示不返回媒体。
        user_category_id (int): 可选用户分类主键，仅返回归属该分类的媒体。
        favorite_only (bool): 是否仅返回当前用户已收藏的媒体。
        person_id (int): 可选人物 ID，仅返回该人物的有效照片，多脸照片不重复。
        category (str): 可选照片分类，cat 表示含猫照片，undetected 表示无脸无猫照片，不能与 person_id 同时使用。
    返回值说明：统一 JSON 响应，data 为游标分页结果。
    """
    limit: int = request.args.get('limit', default=50, type=int)
    last_path: str = request.args.get('last_path', default='').strip()
    anchor_path: str = request.args.get('anchor_path', default='').strip()
    before_path: str = request.args.get('before_path', default='').strip()
    sort_by: str = request.args.get('sort_by', default='album_time')
    order_asc: bool = request.args.get('order_asc', default='false').lower() == 'true'
    search_query: str = request.args.get('search', default='').strip()
    file_type: str = request.args.get('file_type', default='').strip()
    if file_type not in ('', FileType.IMAGE.value, FileType.VIDEO.value):
        file_type = ''
    file_types: Optional[List[str]] = _parse_file_types()
    raw_user_category_id: Optional[str] = request.args.get('user_category_id')
    user_category_id: Optional[int] = _parse_positive_int(raw_user_category_id)
    if raw_user_category_id not in (None, '') and user_category_id is None:
        return error_response(t('album_user_category_invalid'), 400)
    favorite_only: bool = request.args.get('favorite_only', default='false').lower() == 'true'
    raw_person_id: Optional[str] = request.args.get('person_id')
    person_id: Optional[int] = _parse_positive_int(raw_person_id)
    if raw_person_id is not None and person_id is None:
        return error_response(t('face_person_invalid_params'), 400)
    category: str = request.args.get('category', default='').strip()
    if category not in ('', 'cat', 'undetected') or (category and person_id is not None):
        return error_response(t('album_category_invalid'), 400)

    result: CursorPaginationResult = AlbumService.get_album_list(
        limit, sort_by, order_asc, search_query, file_type,
        last_path, anchor_path, before_path, person_id=person_id, category=category,
        file_types=file_types, user_category_id=user_category_id,
        favorite_only=favorite_only, user_id=_get_current_user_id()
    )
    return success_response(t('album_list_success'), data=asdict(result))


@album_bp.route('/category/counts', methods=['GET'])
@token_required
def get_album_category_counts() -> Tuple[Any, int]:
    """
    用途说明：获取照片分类页面人物、猫和未检出入口的有效照片数量。
    入参说明：无，仓库上下文来自请求中间件或 Query 参数 repo_id。
    返回值说明：统一 JSON 响应，data 为 PhotoCategoryCountsResult。
    """
    try:
        result: PhotoCategoryCountsResult = AlbumService.get_photo_category_counts()
    except Exception as e:
        LogUtils.error(t('album_category_counts_failed_log', error=str(e)))
        return error_response(t('album_category_counts_failed'), 500)
    return success_response(t('album_category_counts_success'), data=asdict(result))


@album_bp.route('/axis', methods=['GET'])
@token_required
def get_album_axis() -> Tuple[Any, int]:
    """
    用途说明：获取相册年份、月份、日期或文件名首字母轴及每组首条媒体路径。
    入参说明（Query）：
        level (str): 轴层级，可选 year、month、day、initial。
        year (str): 查询月份轴或日期轴时的年份，格式 YYYY。
        month (int): 查询日期轴时的月份，范围 1-12。
        sort_by (str): 媒体排序字段，默认 album_time。
        order_asc (bool): 是否升序，默认 false。
        search (str): 文件名搜索关键词。
        file_type (str): 兼容旧接口的媒体类型筛选，空串为全部，可选 image/video。
        file_types (str): 媒体类型多选，逗号分隔，例如 image,video。
        user_category_id (int): 可选用户分类主键，仅聚合归属该分类的媒体。
        favorite_only (bool): 是否仅聚合当前用户已收藏的媒体。
        person_id (int): 可选人物 ID，仅聚合该人物的有效照片。
        category (str): 可选照片分类，cat 表示含猫照片，undetected 表示无脸无猫照片，不能与 person_id 同时使用。
    返回值说明：统一 JSON 响应，data 为 AlbumAxisResult。
    """
    level: str = request.args.get('level', default='').strip()
    if level not in ('year', 'month', 'day', 'initial'):
        return error_response(t('album_axis_invalid_params'), 400)

    year: str = request.args.get('year', default='').strip()
    month: int = request.args.get('month', default=0, type=int)
    if level in ('month', 'day') and (len(year) != 4 or not year.isdigit()):
        return error_response(t('album_axis_invalid_params'), 400)
    if level == 'day' and not 1 <= month <= 12:
        return error_response(t('album_axis_invalid_params'), 400)

    sort_by: str = request.args.get('sort_by', default='album_time')
    order_asc: bool = request.args.get('order_asc', default='false').lower() == 'true'
    search_query: str = request.args.get('search', default='').strip()
    file_type: str = request.args.get('file_type', default='').strip()
    if file_type not in ('', FileType.IMAGE.value, FileType.VIDEO.value):
        file_type = ''
    file_types: Optional[List[str]] = _parse_file_types()
    raw_user_category_id: Optional[str] = request.args.get('user_category_id')
    user_category_id: Optional[int] = _parse_positive_int(raw_user_category_id)
    if raw_user_category_id not in (None, '') and user_category_id is None:
        return error_response(t('album_user_category_invalid'), 400)
    favorite_only: bool = request.args.get('favorite_only', default='false').lower() == 'true'
    raw_person_id: Optional[str] = request.args.get('person_id')
    person_id: Optional[int] = _parse_positive_int(raw_person_id)
    if raw_person_id is not None and person_id is None:
        return error_response(t('face_person_invalid_params'), 400)
    category: str = request.args.get('category', default='').strip()
    if category not in ('', 'cat', 'undetected') or (category and person_id is not None):
        return error_response(t('album_category_invalid'), 400)

    result: AlbumAxisResult = AlbumService.get_axis(
        level, sort_by, order_asc, search_query, file_type, year, month,
        person_id=person_id, category=category, file_types=file_types,
        user_category_id=user_category_id, favorite_only=favorite_only,
        user_id=_get_current_user_id()
    )
    return success_response(t('album_axis_success'), data=asdict(result))


@album_bp.route('/user-categories', methods=['GET'])
@token_required
def list_album_user_categories() -> Tuple[Any, int]:
    """
    用途说明：获取当前仓库的全部用户自定义分类及各分类有效媒体数量，所有登录成员均可读取。
    入参说明：无，仓库上下文来自请求中间件或 Query 参数 repo_id。
    返回值说明：统一 JSON 响应，data 为 AlbumUserCategoryListResult。
    """
    try:
        result: AlbumUserCategoryListResult = AlbumUserCategoryService.list_categories()
    except Exception as e:
        LogUtils.error(t('album_user_category_list_failed_log', error=str(e)))
        return error_response(t('album_user_category_list_failed'), 500)
    return success_response(t('album_user_category_list_success'), data=asdict(result))


@album_bp.route('/user-categories', methods=['POST'])
@token_required
def create_album_user_category() -> Tuple[Any, int]:
    """
    用途说明：新增相册用户分类，仅系统管理员或仓库管理员可操作，名称不区分大小写且不可重复。
    入参说明（Body）：name (str) - 分类名称，去除首尾空白后 1-30 个字符。
    返回值说明：统一 JSON 响应，data 为新建的 AlbumUserCategoryResult。
    """
    if not _can_manage_album_categories():
        return error_response(t('album_user_category_forbidden'), 403)
    payload: dict = request.get_json(silent=True) or {}
    name: str = AlbumUserCategoryService.normalize_name(payload.get('name', ''))
    error_message: str = _validate_album_category_name(name)
    if error_message:
        return error_response(error_message, 400)
    if AlbumUserCategoryService.is_name_taken(name):
        return error_response(t('album_user_category_duplicate', name=name), 409)
    result: Optional[AlbumUserCategoryResult] = AlbumUserCategoryService.create_category(name)
    if result is None:
        return error_response(t('album_user_category_create_failed'), 500)
    return success_response(t('album_user_category_create_success', name=result.name), data=asdict(result))


@album_bp.route('/user-categories/<int:category_id>', methods=['PUT'])
@token_required
def rename_album_user_category(category_id: int) -> Tuple[Any, int]:
    """
    用途说明：重命名相册用户分类，仅系统管理员或仓库管理员可操作。
    入参说明（Body）：name (str) - 新分类名称，去除首尾空白后 1-30 个字符。
    返回值说明：统一 JSON 响应，data 为更新后的 AlbumUserCategoryResult。
    """
    if not _can_manage_album_categories():
        return error_response(t('album_user_category_forbidden'), 403)
    if AlbumUserCategoryService.get_category(category_id) is None:
        return error_response(t('album_user_category_not_found'), 404)
    payload: dict = request.get_json(silent=True) or {}
    name: str = AlbumUserCategoryService.normalize_name(payload.get('name', ''))
    error_message: str = _validate_album_category_name(name)
    if error_message:
        return error_response(error_message, 400)
    if AlbumUserCategoryService.is_name_taken(name, exclude_category_id=category_id):
        return error_response(t('album_user_category_duplicate', name=name), 409)
    result: Optional[AlbumUserCategoryResult] = AlbumUserCategoryService.rename_category(category_id, name)
    if result is None:
        return error_response(t('album_user_category_rename_failed'), 500)
    return success_response(t('album_user_category_rename_success', name=result.name), data=asdict(result))


@album_bp.route('/user-categories/<int:category_id>', methods=['DELETE'])
@token_required
def delete_album_user_category(category_id: int) -> Tuple[Any, int]:
    """
    用途说明：删除相册用户分类及其媒体归属，仅系统管理员或仓库管理员可操作，不删除媒体文件与收藏。
    入参说明：category_id (int) - 路径中的分类主键。
    返回值说明：统一 JSON 响应，data 为 {category_id}。
    """
    if not _can_manage_album_categories():
        return error_response(t('album_user_category_forbidden'), 403)
    if AlbumUserCategoryService.get_category(category_id) is None:
        return error_response(t('album_user_category_not_found'), 404)
    try:
        deleted: bool = AlbumUserCategoryService.delete_category(category_id)
    except Exception as e:
        LogUtils.error(t('album_user_category_delete_failed_log', category_id=category_id, error=str(e)))
        return error_response(t('album_user_category_delete_failed'), 500)
    if not deleted:
        return error_response(t('album_user_category_delete_failed'), 500)
    return success_response(
        t('album_user_category_delete_success'),
        data={'category_id': category_id}
    )


@album_bp.route('/user-category/assign', methods=['POST'])
@token_required
def assign_album_user_category() -> Tuple[Any, int]:
    """
    用途说明：为单张或多张媒体设置唯一用户分类；category_id 为空表示把媒体移出分类。
    入参说明（Body）：
        file_paths (list[str]) - 媒体完整路径列表，至少一项。
        category_id (int|null) - 目标分类主键；null 或省略表示移出分类。
    返回值说明：统一 JSON 响应，data 为 AlbumUserCategoryAssignResult。
    """
    payload: dict = request.get_json(silent=True) or {}
    raw_paths: Any = payload.get('file_paths')
    if not isinstance(raw_paths, list) or not raw_paths:
        return error_response(t('album_user_category_paths_required'), 400)
    file_paths: List[str] = [str(path).strip() for path in raw_paths if str(path).strip()]
    if not file_paths:
        return error_response(t('album_user_category_paths_required'), 400)

    raw_category_id: Any = payload.get('category_id')
    category_id: Optional[int] = None
    if raw_category_id not in (None, ''):
        try:
            category_id = int(raw_category_id)
        except (TypeError, ValueError):
            return error_response(t('album_user_category_invalid'), 400)
        if category_id <= 0:
            return error_response(t('album_user_category_invalid'), 400)
        if AlbumUserCategoryService.get_category(category_id) is None:
            return error_response(t('album_user_category_not_found'), 404)

    try:
        result: AlbumUserCategoryAssignResult = AlbumUserCategoryService.assign_category(file_paths, category_id)
    except Exception as e:
        LogUtils.error(t('album_user_category_assign_failed_log', error=str(e)))
        return error_response(t('album_user_category_assign_failed'), 500)
    if category_id is None:
        message: str = t('album_user_category_remove_success', count=result.removed_count)
    else:
        message = t('album_user_category_assign_success', name=result.category_name, count=result.updated_count)
    return success_response(message, data=asdict(result))


@album_bp.route('/favorite', methods=['POST'])
@token_required
def toggle_album_favorite() -> Tuple[Any, int]:
    """
    用途说明：收藏或取消收藏一张图片或视频，收藏状态按当前登录用户独立保存。
    入参说明（Body）：
        file_path (str) - 媒体完整路径。
        favorite (bool) - True 表示收藏，False 表示取消收藏。
    返回值说明：统一 JSON 响应，data 为 AlbumFavoriteResult。
    """
    user_id: Optional[int] = _get_current_user_id()
    if user_id is None:
        return error_response(t('album_favorite_user_missing'), 401)
    payload: dict = request.get_json(silent=True) or {}
    file_path: str = str(payload.get('file_path', '')).strip()
    if not file_path:
        return error_response(t('album_favorite_invalid_media'), 400)
    favorite_value: Any = payload.get('favorite')
    if not isinstance(favorite_value, bool):
        return error_response(t('album_favorite_invalid_state'), 400)

    try:
        result: Optional[AlbumFavoriteResult] = AlbumUserCategoryService.set_favorite(
            user_id, file_path, favorite_value
        )
    except Exception as e:
        LogUtils.error(t('album_favorite_toggle_failed_log', error=str(e)))
        return error_response(t('album_favorite_toggle_failed'), 500)
    if result is None:
        return error_response(t('album_favorite_invalid_media'), 404)
    message: str = t(
        'album_favorite_added' if result.is_favorite else 'album_favorite_removed'
    )
    return success_response(message, data=asdict(result))


@album_bp.route('/people', methods=['GET'])
@token_required
def list_album_people() -> Tuple[Any, int]:
    """
    用途说明：单次最多补分组 200 条旧脸后，按人物 ID 游标返回至少有一张有效照片的人物。
    入参说明（Query）：after_id (int) - 人物游标，默认 0；limit (int) - 每批 1-500，默认 100。
    返回值说明：统一 JSON 响应，data 为 FacePeoplePageResult；cluster_pending 表示仍有后续批次，成员可只读访问。
    """
    raw_after_id: Optional[str] = request.args.get('after_id', default='0')
    raw_limit: Optional[str] = request.args.get('limit', default='100')
    try:
        after_id: int = int(raw_after_id)
        limit: int = int(raw_limit)
    except (TypeError, ValueError):
        return error_response(t('face_person_invalid_params'), 400)
    if after_id < 0 or not 1 <= limit <= 500:
        return error_response(t('face_person_invalid_params'), 400)
    try:
        result: FacePeoplePageResult = FacePeopleService.list_people(after_id, limit)
    except Exception as e:
        LogUtils.error(t('face_person_list_failed_log', error=str(e)))
        return error_response(t('face_person_operation_failed'), 500)
    return success_response(t('face_person_list_success'), data=asdict(result))


@album_bp.route('/people/<int:person_id>', methods=['GET'])
@token_required
def get_album_person(person_id: int) -> Tuple[Any, int]:
    """
    用途说明：获取单个人物详情及头像定位信息。
    入参说明：person_id (int) - 路径参数人物 ID，必须为正整数。
    返回值说明：统一 JSON 响应，data 为人物详情；不存在或无有效照片时返回 404。
    """
    if person_id <= 0:
        return error_response(t('face_person_invalid_params'), 400)
    person: Optional[FacePersonResult] = FacePeopleService.get_person(person_id)
    if person is None:
        return error_response(t('face_person_not_found'), 404)
    return success_response(t('face_person_get_success'), data=asdict(person))


@album_bp.route('/people/rename', methods=['POST'])
@token_required
def rename_album_person() -> Tuple[Any, int]:
    """
    用途说明：重命名人物，同名有效人物已存在时把当前人物合并到该人物；仅系统管理员或当前仓库管理员可操作。
    入参说明（JSON）：person_id (int) - 正整数人物 ID；name (str) - trim 后 1-50 个字符。
    返回值说明：统一 JSON 响应，data 为更新或合并后保留人物详情（合并时 id 为保留人物 ID）；参数非法 400，人物无有效照片 404，成员 403。
    """
    if not _can_manage_face_people():
        return error_response(t('user_repo_admin_required'), 403)
    data: dict = request.get_json(silent=True) or {}
    person_id: object = data.get('person_id')
    name_value: object = data.get('name')
    if isinstance(person_id, bool) or not isinstance(person_id, int) or person_id <= 0:
        return error_response(t('face_person_invalid_params'), 400)
    if not isinstance(name_value, str):
        return error_response(t('face_person_invalid_params'), 400)
    name: str = name_value.strip()
    if not 1 <= len(name) <= 50:
        return error_response(t('face_person_invalid_params'), 400)
    person: Optional[FacePersonResult] = FacePeopleService.rename_person(person_id, name)
    if person is None:
        return error_response(t('face_person_not_found'), 404)
    # 返回人物 ID 与请求 ID 不同时表示已合并到同名人物，返回文案同步区分。
    message_key: str = 'face_person_merge_success' if person.id != person_id else 'face_person_rename_success'
    return success_response(t(message_key, name=person.display_name), data=asdict(person))


@album_bp.route('/people/batch-rename', methods=['POST'])
@token_required
def batch_rename_album_people() -> Tuple[Any, int]:
    """
    用途说明：把多个人物分类统一重命名为同一名称，同名人物存在时自动合并；仅系统管理员或当前仓库管理员可操作。
    入参说明（JSON）：person_ids (list[int]) - 1-200 个正整数人物 ID，允许重复；name (str) - trim 后 1-50 个字符。
    返回值说明：统一 JSON 响应，data 为 {person: 保留人物详情, merged_ids: 被合并人物 ID 列表}；
                 参数非法 400，人物无有效照片 404，成员 403。
    """
    if not _can_manage_face_people():
        return error_response(t('user_repo_admin_required'), 403)
    data: dict = request.get_json(silent=True) or {}
    person_ids: object = data.get('person_ids')
    name_value: object = data.get('name')
    if not isinstance(person_ids, list) or not 1 <= len(person_ids) <= 200 \
            or any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in person_ids):
        return error_response(t('face_person_invalid_params'), 400)
    if not isinstance(name_value, str):
        return error_response(t('face_person_invalid_params'), 400)
    name: str = name_value.strip()
    if not 1 <= len(name) <= 50:
        return error_response(t('face_person_invalid_params'), 400)
    try:
        result: Optional[FacePeopleBatchRenameResult] = FacePeopleService.batch_rename_people(
            person_ids, name
        )
    except Exception as e:
        LogUtils.error(t('face_people_batch_rename_failed_log', error=str(e)))
        return error_response(t('face_person_operation_failed'), 500)
    if result is None:
        return error_response(t('face_person_not_found'), 404)
    return success_response(
        t('face_people_batch_rename_success', count=len(result.merged_ids) + 1),
        data=asdict(result)
    )


@album_bp.route('/face/file', methods=['GET'])
@token_required
def get_album_face_file() -> Tuple[Any, int]:
    """
    用途说明：返回有效已索引图片中的全部人脸及人物归属，供照片详情纠错。
    入参说明（Query）：path (str) - 数据库索引中的图片完整路径。
    返回值说明：统一 JSON 响应，data 为 {file_path, faces}；路径非法 400，非有效图片 404。
    """
    file_path: str = request.args.get('path', default='').strip()
    if not file_path:
        return error_response(t('face_person_invalid_params'), 400)
    result: Optional[FaceFileResult] = FacePeopleService.get_file_faces(file_path)
    if result is None:
        return error_response(t('album_media_not_found'), 404)
    return success_response(t('face_person_file_success'), data=asdict(result))


@album_bp.route('/face/correct', methods=['POST'])
@token_required
def correct_album_face() -> Tuple[Any, int]:
    """
    用途说明：事务内纠错单张人脸的人物归属并更新新旧人物质心和统计。
    入参说明（JSON）：face_id (int) - 正整数人脸 ID；person_id (int) - 正整数目标人物 ID。
    返回值说明：统一 JSON 响应，data 为 {face_id, person_id, display_name}；参数非法 400，记录不存在 404，成员 403。
    """
    if not _can_manage_face_people():
        return error_response(t('user_repo_admin_required'), 403)
    data: dict = request.get_json(silent=True) or {}
    face_id: object = data.get('face_id')
    person_id: object = data.get('person_id')
    if isinstance(face_id, bool) or not isinstance(face_id, int) or face_id <= 0 \
            or isinstance(person_id, bool) or not isinstance(person_id, int) or person_id <= 0:
        return error_response(t('face_person_invalid_params'), 400)
    result: Optional[FacePersonCorrectionResult] = FacePeopleService.correct_face(face_id, person_id)
    if result is None:
        return error_response(t('face_person_not_found'), 404)
    return success_response(t('face_person_correct_success'), data=asdict(result))


@album_bp.route('/category/correct', methods=['POST'])
@token_required
def correct_album_photo_category() -> Tuple[Any, int]:
    """
    用途说明：人工修改整张照片分类或恢复自动识别，不修改自动人脸和猫识别数据。
    入参说明（JSON）：file_path (str) - 图片路径；category (str) - person/cat/undetected/auto；person_id (int) - 人物分类时必填。
    返回值说明：统一 JSON 响应，data 为 PhotoCategoryCorrectionResult；参数非法 400，文件或人物无效 404，成员 403。
    """
    if not _can_manage_face_people():
        return error_response(t('user_repo_admin_required'), 403)
    data: dict = request.get_json(silent=True) or {}
    file_path: object = data.get('file_path')
    category: object = data.get('category')
    person_id: object = data.get('person_id')
    if not isinstance(file_path, str) or not file_path.strip() \
            or category not in ('person', 'cat', 'undetected', 'auto'):
        return error_response(t('album_category_invalid'), 400)
    if category == 'person' and (isinstance(person_id, bool) or not isinstance(person_id, int) or person_id <= 0):
        return error_response(t('album_category_invalid'), 400)
    if category != 'person' and person_id is not None:
        return error_response(t('album_category_invalid'), 400)
    try:
        result: Optional[PhotoCategoryCorrectionResult] = FacePeopleService.correct_photo_category(
            file_path.strip(), str(category), person_id if category == 'person' else None
        )
    except Exception as e:
        LogUtils.error(t('album_category_correct_failed_log', error=str(e)))
        return error_response(t('face_person_operation_failed'), 500)
    if result is None:
        return error_response(t('album_media_not_found'), 404)
    return success_response(t('album_category_correct_success'), data=asdict(result))


@album_bp.route('/category/correct-batch', methods=['POST'])
@token_required
def correct_album_photo_categories() -> Tuple[Any, int]:
    """
    用途说明：批量人工修改多张照片分类，跳过无效或已不存在的文件。
    入参说明（JSON）：file_paths (List[str]) - 图片路径列表（最多 2000 条）；category (str) - person/cat/undetected/auto；person_id (int) - 人物分类时必填。
    返回值说明：统一 JSON 响应，data 为 PhotoCategoryBatchCorrectionResult；参数非法 400，全部无效 404，成员 403。
    """
    if not _can_manage_face_people():
        return error_response(t('user_repo_admin_required'), 403)
    data: dict = request.get_json(silent=True) or {}
    file_paths: object = data.get('file_paths')
    category: object = data.get('category')
    person_id: object = data.get('person_id')
    if not isinstance(file_paths, list) or not file_paths or len(file_paths) > 2000 \
            or any(not isinstance(item, str) or not item.strip() for item in file_paths):
        return error_response(t('album_category_invalid'), 400)
    if category not in ('person', 'cat', 'undetected', 'auto'):
        return error_response(t('album_category_invalid'), 400)
    if category == 'person' and (isinstance(person_id, bool) or not isinstance(person_id, int) or person_id <= 0):
        return error_response(t('album_category_invalid'), 400)
    if category != 'person' and person_id is not None:
        return error_response(t('album_category_invalid'), 400)
    try:
        result: Optional[PhotoCategoryBatchCorrectionResult] = FacePeopleService.correct_photo_categories(
            file_paths, str(category), person_id if category == 'person' else None
        )
    except Exception as e:
        LogUtils.error(t('album_category_correct_failed_log', error=str(e)))
        return error_response(t('face_person_operation_failed'), 500)
    if result is None or result.updated_count <= 0:
        return error_response(t('album_media_not_found'), 404)
    if result.skipped_count > 0:
        message: str = t('album_category_batch_correct_partial',
                         updated=result.updated_count, skipped=result.skipped_count)
    else:
        message: str = t('album_category_batch_correct_success', count=result.updated_count)
    return success_response(message, data=asdict(result))


@album_bp.route('/face/avatar', methods=['GET'])
@token_required
def get_album_face_avatar() -> Any:
    """
    用途说明：按数据库人脸 ID 生成 JPEG 头像，图片路径只取有效索引，禁止任意路径读取。
    入参说明（Query）：face_id (int) - 正整数人脸 ID；repo_id (int) - 仓库 ID；token (str) - 登录凭证。
    返回值说明：JPEG 文件流；参数非法 400，索引或文件无效 404。
    """
    _apply_repo_id_from_query()
    face_id: Optional[int] = _parse_positive_int(request.args.get('face_id'))
    if face_id is None:
        return error_response(t('face_person_invalid_params'), 400)
    avatar: Optional[bytes] = FacePeopleService.get_avatar(face_id)
    if avatar is None:
        return error_response(t('face_person_not_found'), 404)
    return send_file(BytesIO(avatar), mimetype='image/jpeg', conditional=False)


@album_bp.route('/media', methods=['GET'])
@token_required
def view_album_media():
    """
    用途说明：按路径返回原始图片/视频文件流，用于相册预览弹窗（视频支持 Range）。
    入参说明（Query）：path (str) - 媒体文件完整路径；repo_id (int) - 仓库 ID；token (str) - 登录凭证。
    返回值说明：文件流或统一错误响应。
    """
    _apply_repo_id_from_query()
    path: str = request.args.get('path', default='').strip()
    file_info: Optional[FileIndexDBModel] = AlbumService.get_media_file(path)
    if file_info is None:
        return error_response(t('album_media_not_found'), 404)

    return send_file(file_info.file_path, conditional=True)


@album_bp.route('/download', methods=['GET'])
@token_required
def download_album_media():
    """
    用途说明：以附件形式下载原始图片/视频文件。
    入参说明（Query）：path (str) - 媒体文件完整路径；repo_id (int) - 仓库 ID；token (str) - 登录凭证。
    返回值说明：附件文件流或统一错误响应。
    """
    _apply_repo_id_from_query()
    path: str = request.args.get('path', default='').strip()
    file_info: Optional[FileIndexDBModel] = AlbumService.get_media_file(path)
    if file_info is None:
        return error_response(t('album_media_not_found'), 404)

    file_name: str = file_info.file_name or os.path.basename(file_info.file_path)
    LogUtils.info(t('album_download_log', user=_get_current_user(), path=file_info.file_path))
    return send_file(
        file_info.file_path,
        as_attachment=True,
        download_name=file_name or None,
        conditional=False
    )


@album_bp.route('/thumbnail/usage', methods=['GET'])
@token_required
def get_thumbnail_usage() -> Tuple[Any, int]:
    """
    用途说明：获取当前配置的缩略图目录占用大小。
    入参说明：无
    返回值说明：统一 JSON 响应，data 为包含 size_bytes 的结果对象。
    """
    result: ThumbnailUsageResult = AlbumService.get_thumbnail_usage()
    return success_response(t('album_thumbnail_usage_success'), data=asdict(result))


@album_bp.route('/thumbnail/generate', methods=['POST'])
@token_required
def generate_missing_thumbnails() -> Tuple[Any, int]:
    """
    用途说明：扫描当前仓库缺少缩略图的有效图片和视频，并分批去重加入缩略图生成队列。
    入参说明：无；仓库 ID 来自请求上下文，仅系统管理员或当前仓库管理员可操作。
    返回值说明：统一 JSON 响应，data 为 {scanned_count, enqueued_count}。
    """
    username: str = _get_current_user()
    repo_id: int = get_current_repo_id()
    if userService.get_repo_permission(username, repo_id) \
            != DBConstants.UserRepositoryPermission.PERMISSION_ADMIN:
        LogUtils.error(t('user_repo_admin_required_log', username=username, repo_id=repo_id, path=request.path))
        return error_response(t('user_repo_admin_required'), 403)

    LogUtils.info(t('thumb_missing_generate_log', user=username, repo_id=repo_id))
    try:
        result: ThumbnailDispatchResult = ThumbnailService.dispatch_missing_media_thumbnails()
    except Exception as e:
        LogUtils.error(t('thumb_missing_generate_error', user=username, repo_id=repo_id, error=str(e)))
        # 异常详情仅写日志，接口返回通用失败文案
        return error_response(t('thumb_missing_generate_failed', error=t('internal_error_generic')), 500)

    if result.enqueued_count > 0:
        message: str = t('thumb_missing_generate_success', count=result.enqueued_count)
    elif result.scanned_count > 0:
        message = t('thumb_missing_generate_already_queued', count=result.scanned_count)
    else:
        message = t('thumb_missing_generate_nothing')
    return success_response(message, data=asdict(result))


@album_bp.route('/settings', methods=['GET'])
@token_required
def get_album_settings():
    """
    用途说明：获取相册设置（缩略图存储路径、全系统统一缩略图最大边长、新增文件自动生成缩略图、自动人脸识别与人物相似度）。
    入参说明：无
    返回值说明：统一 JSON 响应，data 为相册设置对象。
    """
    settings: AlbumSettingsResult = AlbumService.get_settings()
    return success_response(t('album_settings_get_success'), data=asdict(settings))


@album_bp.route('/settings', methods=['POST'])
@token_required
def update_album_settings():
    """
    用途说明：更新相册设置中的缩略图存储路径、全系统统一缩略图最大边长、新增文件自动生成缩略图、自动人脸识别开关与人物相似度。
    入参说明（JSON）：
        thumbnail_dir (str) - 新的缩略图存储路径。
        thumbnail_size (int, 可选) - 全系统缩略图最大边长（像素），仅当前仓库管理员可修改。
        auto_thumbnail_generation (bool, 可选) - 新增文件自动生成缩略图开关，仅当前仓库管理员可修改。
        auto_face_recognition (bool, 可选) - 自动识别新增图片开关，仅系统管理员可修改。
        face_similarity_threshold (float, 可选) - 人物自动匹配余弦相似度，范围 0.10 到 1.00，仅系统管理员可修改。
    返回值说明：统一 JSON 响应，data 为更新后的相册设置对象。
    """
    data: dict = request.get_json(silent=True) or {}
    thumbnail_dir: str = data.get('thumbnail_dir', '')
    thumbnail_size: Optional[int] = data.get('thumbnail_size')
    auto_thumbnail_generation: Optional[bool] = data.get('auto_thumbnail_generation')
    auto_face_recognition: Optional[bool] = data.get('auto_face_recognition')
    raw_face_similarity_threshold: Any = data.get('face_similarity_threshold')
    face_similarity_threshold: Optional[float] = None
    if thumbnail_size is not None:
        if isinstance(thumbnail_size, bool) or not isinstance(thumbnail_size, int) or thumbnail_size <= 0:
            return error_response(t('album_thumbnail_size_invalid', value=thumbnail_size), 400)
    if auto_thumbnail_generation is not None:
        if not isinstance(auto_thumbnail_generation, bool):
            return error_response(t('album_auto_thumbnail_generation_invalid', value=auto_thumbnail_generation), 400)
    if thumbnail_size is not None or auto_thumbnail_generation is not None:
        repo_id: int = get_current_repo_id()
        if userService.get_repo_permission(request.username, repo_id) \
                != DBConstants.UserRepositoryPermission.PERMISSION_ADMIN:
            return error_response(t('user_repo_admin_required'), 403)
    if auto_face_recognition is not None:
        if not isinstance(auto_face_recognition, bool):
            return error_response(t('album_auto_face_recognition_invalid', value=auto_face_recognition), 400)
        if not userService.is_admin(request.username):
            return error_response(t('user_admin_required'), 403)
    if 'face_similarity_threshold' in data:
        if not settingService.is_valid_face_similarity_threshold(raw_face_similarity_threshold):
            return error_response(
                t('album_face_similarity_threshold_invalid', value=raw_face_similarity_threshold), 400
            )
        if not userService.is_admin(request.username):
            return error_response(t('user_admin_required'), 403)
        face_similarity_threshold = float(raw_face_similarity_threshold)

    settings: Optional[AlbumSettingsResult] = AlbumService.update_settings(
        thumbnail_dir, _get_current_user(), thumbnail_size,
        auto_thumbnail_generation, auto_face_recognition, face_similarity_threshold
    )
    if settings is None:
        return error_response(t('album_settings_update_failed'), 500)
    return success_response(t('album_settings_update_success'), data=asdict(settings))


@album_bp.route('/face/status', methods=['GET'])
@admin_required
def get_face_recognition_status() -> Tuple[Any, int]:
    """
    用途说明：获取人脸识别任务状态、队列数量、暂停标志和当前仓库已保存的人脸数量。
    入参说明：无（仓库 ID 来自请求上下文）。
    返回值说明：统一 JSON 响应，data 为 FaceTaskStatusResult；仅系统管理员可访问。
    """
    result: FaceTaskStatusResult = FaceService.get_status()
    return success_response(t('face_status_success'), data=asdict(result))


@album_bp.route('/face/start', methods=['POST'])
@admin_required
def start_face_recognition() -> Tuple[Any, int]:
    """
    用途说明：将当前仓库全部未识别图片去重加入队列，并启动或恢复单线程人脸识别任务。
    入参说明：无（仓库 ID 来自请求上下文）。
    返回值说明：统一 JSON 响应，data 为开始后的任务状态；已有任务运行时返回 409；仅系统管理员可访问。
    """
    if not FaceService.start_task():
        status: FaceTaskStatusResult = FaceService.get_status()
        if status.running:
            return error_response(t('face_task_already_running'), 409)
        return error_response(
            status.message or t('face_task_start_failed', error=t('common.error')),
            500
        )
    result: FaceTaskStatusResult = FaceService.get_status()
    return success_response(t('face_task_start_success'), data=asdict(result))


@album_bp.route('/face/pause', methods=['POST'])
@admin_required
def pause_face_recognition() -> Tuple[Any, int]:
    """
    用途说明：暂停当前仓库的人脸识别任务，保留队列和已处理数据，等待开始按钮恢复。
    入参说明：无（仓库 ID 来自请求上下文）。
    返回值说明：统一 JSON 响应，data 为暂停后的任务状态；当前仓库没有运行任务时返回 409。
    """
    if not FaceService.pause_task():
        return error_response(t('face_task_not_running'), 409)
    result: FaceTaskStatusResult = FaceService.get_status()
    return success_response(t('face_task_pause_success'), data=asdict(result))


@album_bp.route('/face/stop', methods=['POST'])
@admin_required
def stop_face_recognition() -> Tuple[Any, int]:
    """
    用途说明：停止当前仓库的人脸识别任务，并在当前图片处理结束后清空整个待识别队列。
    入参说明：无（仓库 ID 来自请求上下文）。
    返回值说明：统一 JSON 响应，data 为最新任务状态；其他仓库运行中或停止超时返回 409。
    """
    if not FaceService.stop_task():
        status: FaceTaskStatusResult = FaceService.get_status()
        if status.running and status.active_repo_id is not None \
                and status.active_repo_id != status.repo_id:
            return error_response(t('face_task_other_repo_running', repo_id=status.active_repo_id), 409)
        if status.running:
            return error_response(t('face_clear_task_stopping'), 409)
        return error_response(t('face_task_stop_failed'), 500)
    result: FaceTaskStatusResult = FaceService.get_status()
    return success_response(t('face_task_stop_success'), data=asdict(result))


@album_bp.route('/face/clear', methods=['POST'])
@admin_required
def clear_face_recognition_data() -> Tuple[Any, int]:
    """
    用途说明：先停止并清空当前仓库队列，再清空该仓库的人脸特征、人物归属、人物与图片处理状态。
    入参说明：无（仓库 ID 来自请求上下文）。
    返回值说明：统一 JSON 响应，data 为清理后的任务状态；其他仓库运行中或任务未能在 30 秒内停止时返回 409。
    """
    if not FaceService.clear_data():
        status: FaceTaskStatusResult = FaceService.get_status()
        if status.running and status.active_repo_id is not None \
                and status.active_repo_id != status.repo_id:
            return error_response(t('face_task_other_repo_running', repo_id=status.active_repo_id), 409)
        if status.running:
            return error_response(t('face_clear_task_stopping'), 409)
        return error_response(
            t('face_data_clear_failed', error=t('face_data_operation_failed')),
            500
        )
    result: FaceTaskStatusResult = FaceService.get_status()
    return success_response(t('face_data_clear_success'), data=asdict(result))
