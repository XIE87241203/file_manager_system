# -*- coding: utf-8 -*-
import os
import re
from dataclasses import dataclass
from typing import List, Dict, Optional

import imagehash

from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.common.utils import Utils
from backend.common.similarity_type import SimilarityType
from backend.db.db_operations import DBOperations
from backend.file_repository.duplicate_check.checker.video.utils.video_analyzer import VideoAnalyzer
from backend.file_repository.duplicate_check.checker.video.utils.video_comparison_util import \
    VideoComparisonUtil
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.db.video_feature_db_model import VideoFeatureDBModel
from backend.model.video_file_info_result import VideoFileInfoResult


@dataclass
class VideoSimilarityNode:
    """
    用途说明：存储视频相似性树中的节点信息，包含文件路径及相对于组代表视频的相似度。
    属性说明：
        path (str): 视频文件的绝对路径。
        similarity_type (str): 相似类型。
        similarity (float): 与该组代表视频的相似率（0.0-1.0）。
    """
    path: str
    similarity_type: str
    similarity: float


class VideoSimilarityTree:
    """
    用途：视频相似性聚合树，用于通过感知哈希算法将相似的视频自动归类到同一组，并记录相似率。
    """

    def __init__(self, video_analyzer: VideoAnalyzer, frame_similar_distance: int = 5,
                 frame_similarity_rate: float = 0.7, interval_seconds: int = 30,
                 max_duration_diff_ratio: float = 0.6, backwards: bool = False,
                 max_frames: int = -1, filename_ignore_strings: str = "",
                 feature_cache: Optional[Dict[str, Optional[VideoFeatureDBModel]]] = None,
                 frame_resize_size: int = 512):
        """
        用途说明：初始化视频相似性树配置。
        入参说明：
            video_analyzer (VideoAnalyzer): 视频分析器实例。
            frame_similar_distance (int): 相似判定阈值（汉明距离）。
            frame_similarity_rate (float): 帧匹配成功的占比阈值（0.0-1.0）。
            interval_seconds (int): 采样间隔（秒）。
            max_duration_diff_ratio (float): 最大时长比例阈值。
            backwards (bool): 是否从视频结尾倒序生成特征。
            max_frames (int): 单个视频最大抽帧数量，-1 表示不限。
            filename_ignore_strings (str): 文件名查重忽略字符串，逗号分隔（兼容中英文逗号）。
            feature_cache (Optional[Dict[str, Optional[VideoFeatureDBModel]]]): 任务级共享特征缓存，
                MD5 -> 特征对象或 None（未命中占位），与 _video_info_cache 共享同一对象避免重复拷贝哈希串。
            frame_resize_size (int): 抽帧缩放上限（最长边像素，保持宽高比），默认 512。
        返回值说明：无
        """
        # self.video_groups 存储的是相似组列表。
        # 每个组是一个列表，包含多个 VideoSimilarityNode 对象
        self.video_groups: List[List[VideoSimilarityNode]] = []
        # 性能优化：缓存已解析的哈希列表
        self._parsed_hash_cache: Dict[str, List[imagehash.ImageHash]] = {}
        # 性能优化：缓存视频详情（路径 -> VideoFileInfoResult），
        # 避免每次归类/汇总时对组代表重复查库（原实现为 O(视频数×分组数) 次数据库查询）
        self._video_info_cache: Dict[str, VideoFileInfoResult] = {}
        # 文件索引缓存（路径 -> FileIndexDBModel）：MD5/文件名判定与汇总只依赖索引，
        # 无需提前做特征准备，新增视频时写入一次即可供后续组代表比对复用
        self._file_index_cache: Dict[str, FileIndexDBModel] = {}
        # 文件名查重：忽略字符串与「规范化文件名 -> 所属组」映射，
        # 每次查重任务内重建（不落库），value 指向组对象本身以容忍组代表更换
        self._ignore_tokens: List[str] = self._parse_ignore_tokens(filename_ignore_strings)
        self._name_groups: Dict[str, List[VideoSimilarityNode]] = {}
        # 任务级共享视频特征缓存，由 VideoChecker 持有；命中对象与 _video_info_cache 共享引用
        self._feature_cache: Optional[Dict[str, Optional[VideoFeatureDBModel]]] = feature_cache

        self.frame_similar_distance: int = frame_similar_distance
        self.frame_similarity_rate: float = frame_similarity_rate
        self.interval_seconds: int = interval_seconds
        self.max_duration_diff_ratio: float = max_duration_diff_ratio
        self.backwards: bool = backwards
        self.max_frames: int = max_frames
        self.frame_resize_size: int = frame_resize_size
        self.video_analyzer: VideoAnalyzer = video_analyzer

    @staticmethod
    def _parse_ignore_tokens(raw: str) -> List[str]:
        """
        用途说明：解析逗号分隔的文件名忽略字符串，兼容中英文逗号，忽略大小写并去重。
        入参说明：
            raw (str): 用户配置的原始字符串。
        返回值说明：
            List[str]: 去空白、转小写后的忽略词列表。
        """
        if not isinstance(raw, str) or not raw:
            return []
        tokens: List[str] = []
        for item in re.split(r'[,，]', raw.lower()):
            token: str = item.strip()
            if token and token not in tokens:
                tokens.append(token)
        return tokens

    def normalize_video_name(self, file_path: str) -> str:
        """
        用途说明：规范化视频文件名用于文件名查重。
        先去扩展名并转小写，再字面移除忽略字符串，最后把所有符号与下划线统一替换为 '-' 并合并连续符号。
        入参说明：
            file_path (str): 视频文件路径。
        返回值说明：
            str: 规范化后的文件名；若结果为空则返回空串（调用方应跳过文件名规则）。
        """
        stem: str = os.path.splitext(os.path.basename(file_path))[0].lower()
        for token in self._ignore_tokens:
            stem = stem.replace(token, '')
        return re.sub(r'[\W_]+', '-', stem).strip('-')

    def _register_name_group(self, normalized_name: str, group: List[VideoSimilarityNode]) -> None:
        """
        用途说明：登记「规范化文件名 -> 组」映射，保留首次映射避免同名视频被拆散。
        入参说明：
            normalized_name (str): 规范化后的文件名，为空时跳过。
            group (List[VideoSimilarityNode]): 该视频所属组的列表对象。
        返回值说明：无
        """
        if normalized_name:
            self._name_groups.setdefault(normalized_name, group)

    def _build_placeholder_info(self, file_index: FileIndexDBModel) -> VideoFileInfoResult:
        """
        用途说明：为未做帧分析的视频构造轻量详情，仅用于归组与结果汇总。
        入参说明：
            file_index (FileIndexDBModel): 文件索引对象。
        返回值说明：
            VideoFileInfoResult: 带空特征占位的结果对象，duration 为 0.0、video_hashes 为空串。
        """
        return VideoFileInfoResult(
            file_index=file_index,
            video_feature=VideoFeatureDBModel(
                file_md5=file_index.file_md5,
                video_hashes='',
                duration=0.0
            )
        )

    def _ensure_video_info(self, file_index: FileIndexDBModel,
                           real_info: Optional[VideoFileInfoResult] = None) -> VideoFileInfoResult:
        """
        用途说明：获取或缓存视频详情；已有真实详情时保留，否则填充占位详情。
        入参说明：
            file_index (FileIndexDBModel): 文件索引对象。
            real_info (Optional[VideoFileInfoResult]): 帧分析得到的真实详情，传入时覆盖占位。
        返回值说明：
            VideoFileInfoResult: 缓存中的视频详情对象。
        """
        path: str = file_index.file_path
        if path not in self._video_info_cache or real_info is not None:
            self._video_info_cache[path] = real_info or self._build_placeholder_info(file_index)
        return self._video_info_cache[path]

    def _get_representative_index(self, video_path: str) -> Optional[FileIndexDBModel]:
        """
        用途说明：获取组代表的文件索引，供 MD5 判定使用，优先内存缓存。
        入参说明：
            video_path (str): 组代表视频路径。
        返回值说明：
            Optional[FileIndexDBModel]: 文件索引对象，不存在时返回 None。
        """
        if video_path in self._file_index_cache:
            return self._file_index_cache[video_path]
        info: Optional[VideoFileInfoResult] = self._video_info_cache.get(video_path)
        if info:
            self._file_index_cache[video_path] = info.file_index
            return info.file_index
        file_index: Optional[FileIndexDBModel] = DBOperations.get_file_by_path(video_path)
        if file_index:
            self._file_index_cache[video_path] = file_index
        return file_index

    def add_video(self, video_path: str, file_index: Optional[FileIndexDBModel] = None) -> None:
        """
        用途说明：将视频归类到相似组；MD5/文件名用元数据判定，仅帧查重阶段准备特征。
        入参说明：
            video_path (str): 视频文件的磁盘路径。
            file_index (Optional[FileIndexDBModel]): 调用方已持有的文件索引对象，传入时避免重复查库。
        返回值说明：无
        """
        # 0. 获取并缓存文件索引，供 MD5 判定与结果汇总复用
        if file_index is None:
            file_index = DBOperations.get_file_by_path(video_path)
        if file_index is None:
            LogUtils.error(t('video_not_found'))
            return
        self._file_index_cache[video_path] = file_index

        current_path: str = file_index.file_path
        current_md5: str = file_index.file_md5 or ''
        current_name: str = self.normalize_video_name(current_path)

        # 1. MD5 比对：只依赖文件索引，不触发特征准备与抽帧
        for group in self.video_groups:
            representative_index: Optional[FileIndexDBModel] = self._get_representative_index(group[0].path)
            if representative_index and current_md5 and current_md5 == (representative_index.file_md5 or ''):
                LogUtils.info(t('dup_video_md5_matched', name=Utils.get_filename(current_path)))
                self._ensure_video_info(file_index)
                group.append(VideoSimilarityNode(
                    path=current_path,
                    similarity_type=SimilarityType.MD5,
                    similarity=1.0  # MD5 匹配时，与代表视频完全一致
                ))
                self._register_name_group(current_name, group)
                return

        # 2. 规范化文件名命中：只依赖路径与忽略串映射，不触发特征准备与抽帧
        if current_name:
            named_group: Optional[List[VideoSimilarityNode]] = self._name_groups.get(current_name)
            if named_group is not None:
                LogUtils.info(t('dup_video_filename_matched', name=Utils.get_filename(current_path)))
                self._ensure_video_info(file_index)
                named_group.append(VideoSimilarityNode(
                    path=current_path,
                    similarity_type=SimilarityType.FILENAME,
                    similarity=1.0
                ))
                return

        # 3. 帧查重阶段才准备特征（特征库命中或实时抽帧）
        video_info: Optional[VideoFileInfoResult] = self.video_analyzer.create_video_info(
            video_path, self.interval_seconds, self.backwards, file_index=file_index,
            max_frames=self.max_frames, feature_cache=self._feature_cache,
            resize_size=self.frame_resize_size)
        if video_info is None:
            # 视频无法分析帧特征时仍建独立占位组并登记文件名映射，便于后续同名判定
            self._ensure_video_info(file_index)
            standalone_group: List[VideoSimilarityNode] = [VideoSimilarityNode(
                path=current_path,
                similarity_type=SimilarityType.VIDEO_FEATURE,
                similarity=0.0
            )]
            self.video_groups.append(standalone_group)
            self._register_name_group(current_name, standalone_group)
            return

        self._ensure_video_info(file_index, video_info)
        self._compare_video_and_group(video_info)

    def _get_video_info(self, video_path: str) -> Optional[VideoFileInfoResult]:
        """
        用途说明：获取视频详情，优先命中内存缓存，未命中时回退查库并写入缓存。
        入参说明：
            video_path (str): 视频文件的磁盘路径。
        返回值说明：
            Optional[VideoFileInfoResult]: 视频详情对象，不存在时返回 None。
        """
        if video_path in self._video_info_cache:
            return self._video_info_cache[video_path]
        info: Optional[VideoFileInfoResult] = DBOperations.get_video_file_info(video_path)
        if info:
            self._video_info_cache[video_path] = info
        return info

    def _get_or_parse_hashes(self, video_info: VideoFileInfoResult) -> List[imagehash.ImageHash]:
        """
        用途说明：获取视频的哈希列表，优先从本地缓存读取；空结果不缓存以便后续特征补齐。
        入参说明：
            video_info (VideoFileInfoResult): 视频文件详情对象。
        返回值说明：
            List[imagehash.ImageHash]: 解析后的图片哈希对象列表。
        """
        md5: str = video_info.file_index.file_md5
        hashes: List[imagehash.ImageHash] = self._parsed_hash_cache.get(md5, [])
        if not hashes:
            hashes = VideoComparisonUtil.parse_hashes(video_info.video_feature.video_hashes)
            if hashes:
                self._parsed_hash_cache[md5] = hashes
        return hashes

    def _compare_video_and_group(self, video_info: VideoFileInfoResult) -> None:
        """
        用途说明：帧查重归类逻辑。将已有帧特征的视频与各组代表做时长与帧指纹比对并记录相似率。
        入参说明：
            video_info (VideoFileInfoResult): 已完成帧特征准备的待归类视频详情对象。
        返回值说明：无
        """
        current_path: str = video_info.file_index.file_path
        current_name: str = self.normalize_video_name(current_path)

        # 1. 帧指纹比对前置检查：无可用哈希序列时作为独立组返回，不进入时长与帧比对
        current_hashes: List[imagehash.ImageHash] = self._get_or_parse_hashes(video_info)
        if not current_hashes:
            # 异常情况处理：作为独立组，第一个入组 similarity 默认为 0.0
            standalone_group: List[VideoSimilarityNode] = [VideoSimilarityNode(
                path=current_path,
                similarity_type=SimilarityType.VIDEO_FEATURE,
                similarity=0.0
            )]
            self.video_groups.append(standalone_group)
            self._register_name_group(current_name, standalone_group)
            return

        # 2. 时长过滤 + 指纹比对
        for group in self.video_groups:
            # 每一组的第一个元素约定为该组最长的视频（代表视频）
            representative_path: str = group[0].path
            representative: Optional[VideoFileInfoResult] = self._get_video_info(representative_path)

            if not representative:
                continue

            # 快速时长过滤
            if self.max_duration_diff_ratio > 0:
                d1: float = video_info.video_feature.duration
                d2: float = representative.video_feature.duration
                if d1 is not None and d2 is not None:
                    min_d, max_d = (d1, d2) if d1 < d2 else (d2, d1)
                    if max_d > 0 and (min_d / max_d) < self.max_duration_diff_ratio:
                        continue

            # 指纹比对
            rep_hashes: List[imagehash.ImageHash] = self._get_or_parse_hashes(representative)
            similarity: float = VideoComparisonUtil.calculate_max_similarity(
                current_hashes, rep_hashes, self.frame_similar_distance
            )

            if similarity >= self.frame_similarity_rate:
                video_name: str = Utils.get_filename(current_path)
                representative_name: str = Utils.get_filename(representative_path)
                LogUtils.info(t('dup_video_fingerprint_matched', name=video_name, representative=representative_name, similarity=f"{similarity:.2%}"))

                # 创建新节点
                node: VideoSimilarityNode = VideoSimilarityNode(
                    path=current_path, 
                    similarity_type=SimilarityType.VIDEO_FEATURE,
                    similarity=similarity
                )

                # 保持组内第一个视频是时长最长的
                if video_info.video_feature.duration > representative.video_feature.duration:
                    # 如果当前视频更长，它成为新的代表
                    # 原代表视频现在相对于新代表视频的相似度为 similarity
                    group[0].similarity = similarity
                    group.insert(0, node)
                else:
                    group.append(node)
                self._register_name_group(current_name, group)
                return

        # 无匹配组，作为新组的代表，第一个入组 similarity 默认为 0.0
        new_group: List[VideoSimilarityNode] = [VideoSimilarityNode(
            path=current_path, 
            similarity_type=SimilarityType.VIDEO_FEATURE, 
            similarity=0.0
        )]
        self.video_groups.append(new_group)
        self._register_name_group(current_name, new_group)

    def get_similar_video_groups(self, min_group_size: int = 2) -> List[List[VideoFileInfoResult]]:
        """
        用途说明：获取达到规模要求的相似组，并封装相似率。
        入参说明：
            min_group_size (int): 组内成员数量的最小阈值。
        返回值说明：
            List[List[VideoFileInfoResult]]: 符合要求的相似视频组列表。
        """
        results: List[List[VideoFileInfoResult]] = []
        for group in self.video_groups:
            if len(group) >= min_group_size:
                info_group: List[VideoFileInfoResult] = []
                for item in group:
                    # 优先用缓存详情；MD5/文件名命中或无法分析的视频用占位详情兜底，避免丢失成员
                    info: Optional[VideoFileInfoResult] = self._video_info_cache.get(item.path)
                    if info is None:
                        info = self._get_video_info(item.path)
                    if info is None:
                        file_index: Optional[FileIndexDBModel] = self._file_index_cache.get(item.path)
                        if file_index:
                            info = self._ensure_video_info(file_index)
                    if info:
                        info.similarity_rate = item.similarity
                        info.similarity_type = item.similarity_type
                        info_group.append(info)

                if len(info_group) >= min_group_size:
                    results.append(info_group)
        return results
