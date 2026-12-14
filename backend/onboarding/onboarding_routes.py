from dataclasses import asdict
from typing import Any, Optional, Tuple

from flask import Blueprint, request

from backend.auth.auth_middleware import token_required
from backend.common.i18n_utils import t
from backend.common.repo_context import get_current_repo_id
from backend.common.response import error_response, success_response
from backend.db.db_constants import DBConstants
from backend.onboarding.onboarding_models import OnboardingStatusResult
from backend.onboarding.onboarding_service import OnboardingService
from backend.user.user_service import userService

# 创建新手引导模块的蓝图
onboarding_bp = Blueprint('onboarding', __name__)


@onboarding_bp.route('/status', methods=['GET'])
@token_required
def get_onboarding_status() -> Tuple[Any, int]:
    """
    用途说明：获取当前仓库的新手引导阶段，供首页决定是否弹出配置目录或建立索引的引导。
    入参说明：Query 参数 repo_id (int, 可选)，缺省取请求上下文中的当前仓库。
    返回值说明：统一 JSON 响应，data 为 {repo_id, stage, directory_count, indexed_count, scan_in_progress}。
    """
    repo_id: Optional[int] = request.args.get('repo_id', type=int)
    if repo_id is None:
        repo_id = get_current_repo_id()
    # 引导动作（配置目录、建立索引）都要求仓库管理员权限，成员无需看到引导
    if userService.get_repo_permission(request.username, repo_id) \
            != DBConstants.UserRepositoryPermission.PERMISSION_ADMIN:
        return error_response(t('user_repo_admin_required'), 403)

    result: Optional[OnboardingStatusResult] = OnboardingService.get_status(repo_id)
    if result is None:
        return error_response(t('request_params_error'), 400)
    return success_response(t('onboarding_status_success'), data=asdict(result))
