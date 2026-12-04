from dataclasses import dataclass
from typing import Optional


@dataclass
class ThumbnailResult:
    """
    用途：缩略图按需生成结果数据类（统一缩略图生成接口的返回结构）。
    字段说明：
        file_path (str): 源文件完整路径。
        thumbnail_path (Optional[str]): 已存在或生成完成的缩略图物理路径；尚未完成时为 None。
        queued (bool): 是否已加入异步生成队列。
    """
    file_path: str = ''
    thumbnail_path: Optional[str] = None
    queued: bool = False