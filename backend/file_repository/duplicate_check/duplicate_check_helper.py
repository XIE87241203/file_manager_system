from typing import List, Set

from backend.db.db_operations import DBOperations
from backend.file_repository.duplicate_check.checker.image_checker import ImageChecker
from backend.file_repository.duplicate_check.checker.md5_checker import MD5Checker
from backend.file_repository.duplicate_check.checker.video.video_checker import VideoChecker
from backend.model.db.duplicate_group_db_model import DuplicateGroupDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.setting.setting_service import settingService


class DuplicateCheckHelper:
    """
    用途：文件查重助手，负责根据文件类型协调不同的查重策略。
    """

    def __init__(self) -> None:
        """
        用途：初始化查重助手，实例化所有注册的检查器。从配置中加载参数。
        """
        # 从 settings 中读取查重配置
        dup_config = settingService.get_config().duplicate_check
        
        # 初始化视频检查器
        video_checker: VideoChecker = VideoChecker(
            frame_similar_distance=dup_config.video_frame_similar_distance,
            frame_similarity_rate=dup_config.video_frame_similarity_rate,
            interval_seconds=dup_config.video_interval_seconds,
            max_duration_diff_ratio=dup_config.video_max_duration_diff_ratio,
            backwards=dup_config.video_backwards,
            max_frames=dup_config.video_max_frames,
            filename_ignore_strings=dup_config.video_filename_ignore_strings,
            frame_resize_size=dup_config.video_frame_resize_size
        )
        
        # 初始化图片检查器
        image_checker: ImageChecker = ImageChecker(
            threshold=dup_config.image_threshold
        )
        
        # 维护一个检查器列表，注意顺序：专用检查器在前，兜底检查器在后
        self.checkers = [video_checker, image_checker, MD5Checker()]
        # 保留图片/视频检查器引用，供批量预取特征使用
        self.image_checker: ImageChecker = image_checker
        self.video_checker: VideoChecker = video_checker
        # 持久化忽略清单：查重时跳过被忽略的文件，避免重扫再次产出重复组
        self.ignored_paths: Set[str] = DBOperations.get_ignored_path_set()

    def preload_features(self, file_infos: List[FileIndexDBModel]) -> None:
        """
        用途：按批预取本批文件的图片/视频感知哈希特征到内存缓存，减少逐文件查库的连接开销。
        入参说明：
            file_infos (List[FileIndexDBModel]): 本批待录入的文件索引列表（内部按类型自动过滤）。
        返回值说明：无
        """
        self.image_checker.preload_features(file_infos)
        self.video_checker.preload_features(file_infos)

    def add_file(self, file_info: FileIndexDBModel) -> None:
        """
        用途：遍历检查器列表，利用检查器的 is_supported 方法进行文件分发录入。
        被列入持久化忽略清单的文件会被跳过，不再参与本次查重。
        """
        # 跳过已被用户忽略的文件
        if file_info.file_path in self.ignored_paths:
            return

        # 遍历所有检查器，找到第一个支持该路径的检查器并处理
        for checker in self.checkers:
            if checker.is_supported(file_info.file_path):
                checker.add_file(file_info)
                break

    def get_all_results(self) -> List[DuplicateGroupDBModel]:
        """
        用途：汇总所有检查器的查重结果。
        返回值说明：
            List[DuplicateGroupDBModel]: 合并后的重复文件组列表。
        """
        all_results: List[DuplicateGroupDBModel] = []
        for checker in self.checkers:
            all_results.extend(checker.get_results())
        return all_results
