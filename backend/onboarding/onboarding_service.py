from typing import List, Optional

from backend.common.log_utils import LogUtils
from backend.db.db_operations import DBOperations
from backend.file_repository.scan_service import ScanService
from backend.onboarding.onboarding_models import OnboardingStage, OnboardingStatusResult
from backend.repository.repository_service import repositoryService


class OnboardingService:
    """
    用途：首页新手引导状态判定服务。
    说明：只读当前仓库的配置、索引数量与扫描任务状态，不写入任何数据、不新增数据表，
    不依赖仓库/文件/扫描模块的业务逻辑，便于后续独立演进。
    """

    @staticmethod
    def _normalize_directories(directories: Optional[List[str]]) -> List[str]:
        """
        用途：过滤空白目录项，得到真正生效的目录列表。
        入参说明：directories (Optional[List[str]]) - 仓库配置中的目录原始列表。
        返回值说明：List[str] - 去掉首尾空白后非空的目录列表。
        """
        if not directories:
            return []
        return [item for item in directories if isinstance(item, str) and item.strip()]

    @staticmethod
    def get_status(repo_id: int) -> Optional[OnboardingStatusResult]:
        """
        用途：判定当前仓库处于哪个引导阶段。
        入参说明：repo_id (int) - 目标仓库 ID。
        返回值说明：Optional[OnboardingStatusResult] - 仓库 ID 非法时返回 None。
        """
        if repo_id <= 0:
            return None

        config = repositoryService.get_config(repo_id)
        directories: List[str] = OnboardingService._normalize_directories(config.directories)
        if not directories:
            return OnboardingStatusResult(
                repo_id=repo_id,
                stage=OnboardingStage.NO_PATH,
                directory_count=0,
                indexed_count=0,
                scan_in_progress=False
            )

        try:
            indexed_count: int = DBOperations.get_file_index_count()
        except Exception as e:
            # 索引统计失败不阻塞首页引导，按“尚未建立索引”处理并记录日志
            LogUtils.error(f'onboarding: 获取文件索引数量失败 repo_id={repo_id} error={e}')
            indexed_count = 0

        try:
            scan_in_progress: bool = ScanService.is_task_active()
        except Exception as e:
            LogUtils.error(f'onboarding: 获取扫描任务状态失败 repo_id={repo_id} error={e}')
            scan_in_progress = False

        stage: str = OnboardingStage.READY if indexed_count > 0 else OnboardingStage.NO_INDEX
        return OnboardingStatusResult(
            repo_id=repo_id,
            stage=stage,
            directory_count=len(directories),
            indexed_count=indexed_count,
            scan_in_progress=scan_in_progress
        )
