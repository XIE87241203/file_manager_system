# -*- coding: utf-8 -*-
"""
@author: 视频分析器
@time: 2024/05/22
"""
import os
import threading
from typing import Dict, List, Optional

import cv2
import imagehash
from PIL import Image

from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.db.db_operations import DBOperations
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.db.video_feature_db_model import VideoFeatureDBModel
from backend.model.video_file_info_result import VideoFileInfoResult

# 抽帧缩放上限（最长边像素，保持宽高比）：仅在原帧超过上限时缩小，不放大
DEFAULT_FRAME_RESIZE_SIZE: int = 512
MIN_FRAME_RESIZE_SIZE: int = 64
MAX_FRAME_RESIZE_SIZE: int = 2048


class VideoAnalyzer:
    """
    用途：视频分析器类（单例），提供视频时长获取、关键帧提取、生成视频信息等功能。
    支持多线程并发调用。
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs) -> 'VideoAnalyzer':
        """
        用途：实现单例模式，确保全局只有一个 VideoAnalyzer 实例。
        入参说明：无
        返回值说明：VideoAnalyzer - 单例实例
        """
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    cls._instance = super(VideoAnalyzer, cls).__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        """
        用途：初始化视频分析器。使用标识位确保初始化逻辑只运行一次。
        入参说明：无
        返回值说明：无
        """
        if self._initialized:
            return

        with self._lock:
            if self._initialized:
                return
            self._initialized = True

    def get_video_duration(self, cap: cv2.VideoCapture, video_path: str) -> Optional[float]:
        """
        用途：使用 OpenCV 获取视频的总时长（单位：秒）。

        入参说明：
            - cap (cv2.VideoCapture): 已打开的视频捕获对象。
            - video_path (str): 视频文件路径。

        返回值说明：
            - Optional[float]: 视频时长，失败返回 None。
        """
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)

        if fps <= 0 or frame_count <= 0:
            LogUtils.info(t('dup_video_duration_error', path=video_path))
            return None

        return frame_count / fps

    def extract_frame_hash(self, cap: cv2.VideoCapture, timestamp: float,
                           resize_size: int = DEFAULT_FRAME_RESIZE_SIZE) -> Optional[
        imagehash.ImageHash]:
        """
        用途：从视频的指定时间点提取单帧，按最长边等比缩放后计算其感知哈希（pHash）。

        入参说明：
            - cap (cv2.VideoCapture): 视频捕获对象。
            - timestamp (float): 时间戳（秒）。
            - resize_size (int): 抽帧缩放上限（最长边像素，保持宽高比），默认 512。
              仅在原帧最长边超过该值时缩小，避免 4K 整帧直接进入 PIL 转换与 DCT。

        返回值说明：
            - Optional[imagehash.ImageHash]: 帧的哈希值。
        """
        cap.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
        ret, frame = cap.read()

        if not ret or frame is None:
            return None

        # 优化：先按最长边等比缩小再转 RGB 生成 PIL Image，显著降低高分辨率帧的 CPU 与内存开销
        try:
            size: int = resize_size if isinstance(resize_size, int) and not isinstance(resize_size, bool) \
                and MIN_FRAME_RESIZE_SIZE <= resize_size <= MAX_FRAME_RESIZE_SIZE \
                else DEFAULT_FRAME_RESIZE_SIZE
            height, width = frame.shape[:2]
            if max(height, width) > size:
                scale: float = size / float(max(height, width))
                new_width: int = max(1, int(round(width * scale)))
                new_height: int = max(1, int(round(height * scale)))
                frame = cv2.resize(frame, (new_width, new_height), interpolation=cv2.INTER_AREA)
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            return imagehash.phash(image)
        except Exception as e:
            LogUtils.debug(t('dup_video_frame_hash_failed', error=str(e)))
            return None

    def generate_hash_sequence(self, cap: cv2.VideoCapture, video_path: str, interval: int,
                               duration: float, backwards: bool = False,
                               max_frames: int = -1,
                               resize_size: int = DEFAULT_FRAME_RESIZE_SIZE) -> List[imagehash.ImageHash]:
        """
        用途：按固定时间间隔为视频生成哈希序列（指纹）。

        入参说明：
            - cap (cv2.VideoCapture): 视频捕获对象。
            - video_path (str): 视频文件路径。
            - interval (int): 采样间隔（秒）。
            - duration (float): 视频时长。
            - backwards (bool): 是否从视频结尾倒序生成特征。
            - max_frames (int): 最大抽帧数量，-1 表示不限。仅截取采样序列的前 N 个时间点
              （倒序时即片尾 N 帧、正序时即片头 N 帧），保持固定间隔与锚点方向不变，
              确保不同时长版本（如片头插广告）的帧网格依然对齐。
            - resize_size (int): 抽帧缩放上限（最长边像素，保持宽高比），默认 512。

        返回值说明：
            - List[imagehash.ImageHash]: 哈希序列。
        """
        hashes = []
        if backwards:
            # 倒序采样：从总时长开始，步长为 -interval，直到 0
            time_range = list(range(int(duration), -1, -interval))
        else:
            # 正序采样：从 0 开始，步长为 interval，直到总时长
            time_range = list(range(0, int(duration), interval))

        # 限张：仅保留采样方向上的前 N 个时间点，不改变间隔与锚点
        if max_frames > 0:
            time_range = time_range[:max_frames]

        for timestamp in time_range:
            frame_hash = self.extract_frame_hash(cap, float(timestamp), resize_size=resize_size)
            if frame_hash:
                hashes.append(frame_hash)
            else:
                LogUtils.info(t('dup_video_sample_failed', path=video_path, time=timestamp))
        return hashes

    def create_video_info(self, video_path: str, interval_seconds: int, backwards: bool = False,
                          file_index: Optional[FileIndexDBModel] = None,
                          max_frames: int = -1,
                          feature_cache: Optional[Dict[str, Optional[VideoFeatureDBModel]]] = None,
                          resize_size: int = DEFAULT_FRAME_RESIZE_SIZE) -> Optional[VideoFileInfoResult]:
        """
        用途：根据视频路径生成 VideoInfoCache 对象。

        入参说明：
            - video_path (str): 视频文件路径。
            - interval_seconds (int): 哈希采样间隔。
            - backwards (bool): 是否从视频结尾倒叙生成。
            - file_index (Optional[FileIndexDBModel]): 调用方已持有的文件索引对象；
              传入时直接复用，避免按路径重复查库。
            - max_frames (int): 最大抽帧数量，-1 表示不限（仅对新分析的视频生效，
              已缓存特征沿用生成时的序列）。
            - feature_cache (Optional[Dict[str, Optional[VideoFeatureDBModel]]]): 任务级共享特征缓存，
              命中时直接复用其中的对象（None 表示已预取确认无特征），避免逐文件单条查库。
            - resize_size (int): 抽帧缩放上限（最长边像素，保持宽高比），默认 512；
              仅对新分析的视频生效，已缓存特征沿用生成时的序列。

        返回值说明：
            - Optional[VideoInfoCache]: 视频信息对象。
        """
        if not os.path.exists(video_path):
            LogUtils.error(t('video_not_found'))
            return None

        try:
            # 修复点 3：优先复用调用方传入的索引，其次从数据库索引获取 MD5，避免重复计算大文件的 MD5 (耗时 IO)
            file_idx: Optional[FileIndexDBModel] = file_index
            if file_idx is None:
                file_idx = DBOperations.get_file_by_path(video_path)
            if file_idx is None:
                return None

            # 2. 优先命中任务级共享特征缓存（None 表示已批量查库确认无特征），否则单条查特征库
            md5: str = file_idx.file_md5
            if feature_cache is not None and md5 in feature_cache:
                video_feature = feature_cache[md5]
            else:
                video_feature = DBOperations.get_video_features_by_md5(md5)
                if feature_cache is not None:
                    feature_cache[md5] = video_feature

            if video_feature and video_feature.video_hashes:
                LogUtils.info(t('dup_video_feature_matched', path=video_path))
                video_info = VideoFileInfoResult(
                    file_index=file_idx,
                    video_feature=video_feature
                )
                return video_info

            # 3. 实时分析视频
            cap = cv2.VideoCapture(video_path)
            try:
                if not cap.isOpened():
                    LogUtils.error(t('dup_video_open_failed', path=video_path))
                    return None

                duration = self.get_video_duration(cap, video_path)
                if duration is None:
                    return None

                LogUtils.info(t('dup_video_generating_hashes', backwards=backwards, path=video_path))
                video_hashes_list = self.generate_hash_sequence(cap, video_path, interval_seconds,
                                                                duration, backwards, max_frames,
                                                                resize_size=resize_size)

                if not video_hashes_list:
                    LogUtils.info(t('dup_video_no_valid_hashes', path=video_path))
                    return None

                video_hashes_str = ",".join(map(str, video_hashes_list))

                # 更新或创建特征记录
                if video_feature is None:
                    video_feature = VideoFeatureDBModel(file_md5=file_idx.file_md5,
                                                        video_hashes=video_hashes_str, duration=duration)
                else:
                    video_feature.video_hashes = video_hashes_str
                    video_feature.duration = duration

                # 4. 持久化并写回共享缓存，避免同 MD5 的其他路径重复查库或重抽帧
                DBOperations.add_video_features(video_feature)
                if feature_cache is not None:
                    feature_cache[md5] = video_feature
                return VideoFileInfoResult(
                    file_index=file_idx,
                    video_feature=video_feature
                )
            finally:
                cap.release()

        except Exception as e:
            LogUtils.error(t('dup_video_process_error', path=video_path, error=str(e)))
            return None
