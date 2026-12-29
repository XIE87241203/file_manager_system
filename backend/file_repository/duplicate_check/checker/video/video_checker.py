from typing import Dict, List, Optional

from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.common.utils import Utils
from backend.db.db_operations import DBOperations
from backend.file_repository.duplicate_check.checker.base_checker import BaseDuplicateChecker
from backend.file_repository.duplicate_check.checker.video.utils.video_analyzer import VideoAnalyzer
from backend.file_repository.duplicate_check.checker.video.utils.video_similarity_Tree import \
    VideoSimilarityTree
from backend.model.db.duplicate_group_db_model import DuplicateGroupDBModel, DuplicateFileDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.db.video_feature_db_model import VideoFeatureDBModel
from backend.model.video_file_info_result import VideoFileInfoResult


class VideoChecker(BaseDuplicateChecker):
    """
    用途：视频文件查重检查器，通过感知哈希和相似性树识别内容重复或高度相似的视频。
    """

    def __init__(self, frame_similar_distance: int = 5,
                 frame_similarity_rate: float = 0.7, interval_seconds: int = 30,
                 max_duration_diff_ratio: float = 0.6, backwards: bool = False,
                 max_frames: int = -1, filename_ignore_strings: str = "",
                 frame_resize_size: int = 512):
        """
        用途：初始化视频检查器，配置分析引擎。
        入参说明：
            - frame_similar_distance (int): 相似判定阈值（汉明距离）。
            - frame_similarity_rate (float): 帧匹配成功的占比阈值（0.0-1.0）。
            - interval_seconds (int): 采样间隔（秒）。
            - max_duration_diff_ratio (float): 最大时长比例阈值。
            - backwards (bool): 是否从视频结尾倒序生成特征。
            - max_frames (int): 单个视频最大抽帧数量，-1 表示不限。
            - filename_ignore_strings (str): 文件名查重忽略字符串，逗号分隔（兼容中英文逗号）。
            - frame_resize_size (int): 抽帧缩放上限（最长边像素，保持宽高比），默认 512。
        """
        # 获取 VideoAnalyzer 单例
        self.analyzer: VideoAnalyzer = VideoAnalyzer()

        # 任务级共享特征缓存（MD5 -> 特征对象或 None），随检查器销毁，不挂在 VideoAnalyzer 单例上
        self._feature_cache: Dict[str, Optional[VideoFeatureDBModel]] = {}

        # 初始化相似度树，用于管理视频分组
        self.tree: VideoSimilarityTree = VideoSimilarityTree(
            self.analyzer,
            frame_similar_distance=frame_similar_distance,
            frame_similarity_rate=frame_similarity_rate,
            interval_seconds=interval_seconds,
            max_duration_diff_ratio=max_duration_diff_ratio,
            backwards=backwards,
            max_frames=max_frames,
            filename_ignore_strings=filename_ignore_strings,
            feature_cache=self._feature_cache,
            frame_resize_size=frame_resize_size
        )

    def preload_features(self, file_infos: List[FileIndexDBModel]) -> None:
        """
        用途说明：按批预取视频感知特征到任务级共享缓存（单次连接查询一批 MD5），
        消除帧查重阶段逐文件单条查库的连接开销；未命中的 MD5 写入 None 占位防止重复查库。
        入参说明：file_infos (List[FileIndexDBModel]): 本批待录入的文件索引列表（内部自动过滤非视频）。
        返回值说明：无
        """
        pending_md5s: List[str] = []
        seen: set = set()
        for info in file_infos:
            md5: str = info.file_md5
            if md5 and md5 not in self._feature_cache and md5 not in seen \
                    and Utils.is_video_file(info.file_path):
                seen.add(md5)
                pending_md5s.append(md5)

        batch_size: int = 500
        for start in range(0, len(pending_md5s), batch_size):
            chunk: List[str] = pending_md5s[start:start + batch_size]
            features: List[VideoFeatureDBModel] = DBOperations.get_video_features_by_md5s(chunk)
            found_map: Dict[str, VideoFeatureDBModel] = {f.file_md5: f for f in features}
            for md5 in chunk:
                self._feature_cache[md5] = found_map.get(md5)

    def add_file(self, file_info: FileIndexDBModel) -> None:
        """
        用途：录入一个视频文件信息进行相似度分析。
        入参说明：
            file_info (FileIndexDBModel): 文件索引对象。
        返回值说明：
            None
        """
        if Utils.is_video_file(file_info.file_path):
            LogUtils.info(t('dup_video_checker_processing', path=file_info.file_path))
            # 将视频添加到相似性树中进行分析（直接传入索引对象，避免按路径重复查库）
            self.tree.add_video(file_info.file_path, file_index=file_info)

    def get_results(self) -> List[DuplicateGroupDBModel]:
        """
        用途：获取视频查重分析后的结果。
        入参说明：无
        返回值说明：
            List[DuplicateGroupDBModel]: 查重结果组列表。每组包含重复文件的详细信息。
        """
        # 获取所有成员数量达到最小规模（默认2个）的相似组
        similar_groups: List[List[VideoFileInfoResult]] = self.tree.get_similar_video_groups()

        results: List[DuplicateGroupDBModel] = []
        for i, group in enumerate(similar_groups):
            # 构造 DuplicateFileDBModel 列表
            duplicate_files: List[DuplicateFileDBModel] = []
            for video in group:
                duplicate_files.append(DuplicateFileDBModel(
                    file_path=video.file_index.file_path,
                    similarity_type=video.similarity_type,
                    similarity_rate=video.similarity_rate
                ))

            # 创建重复组对象
            group_obj: DuplicateGroupDBModel = DuplicateGroupDBModel(
                group_name=f"video_sim_{i}",
                files=duplicate_files
            )
            results.append(group_obj)

        return results

    def is_supported(self, file_path: str) -> bool:
        """
        用途说明：查询该检查器是否支持处理指定路径的文件。
        入参说明：
            file_path (str): 文件完整路径。
        返回值说明：
            bool: 如果支持则返回 True，否则返回 False。
        """
        return Utils.is_video_file(file_path)
