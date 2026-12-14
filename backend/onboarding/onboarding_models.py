from dataclasses import dataclass


class OnboardingStage:
    """
    用途说明：新手引导阶段的字符串枚举，避免前后端各自硬编码阶段名。
    """
    # 当前仓库还没有配置任何文件目录
    NO_PATH: str = 'no_path'
    # 已配置目录，但文件索引为空（从未成功建立索引）
    NO_INDEX: str = 'no_index'
    # 已完成配置与索引，无需引导
    READY: str = 'ready'


@dataclass
class OnboardingStatusResult:
    """
    用途说明：新手引导状态结果，供首页决定弹哪一个引导弹窗。
    repo_id: 当前仓库 ID
    stage: no_path / no_index / ready
    directory_count: 已配置的文件目录数量
    indexed_count: 当前仓库文件索引记录数
    scan_in_progress: 当前是否有运行中或已暂停的扫描任务
    """
    repo_id: int
    stage: str
    directory_count: int
    indexed_count: int
    scan_in_progress: bool
