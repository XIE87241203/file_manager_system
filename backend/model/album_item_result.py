from dataclasses import dataclass
from typing import Optional


@dataclass
class AlbumItemResult:
    """
    用途：相册瀑布流单个媒体项的 API 返回数据类（图片 / 视频）
    """
    file_path: str = ""                          # 文件完整路径
    file_name: str = ""                          # 文件名（含后缀）
    filename_initial: str = "#"                  # 文件名首字母（中文取拼音首字母），用于字母尺分组
    file_type: str = ""                          # 媒体类型：image / video
    file_size: int = 0                           # 文件大小（字节）
    thumbnail_path: Optional[str] = None         # 缩略图物理路径，空表示尚未生成
    video_duration: Optional[float] = None       # 视频时长（秒），图片为空
    scan_time: Optional[str] = None              # 文件入库（扫描）时间
    file_mtime: Optional[str] = None             # 文件最后修改时间（EXIF 时间缺失时的兜底）
    file_exif_time: Optional[str] = None         # EXIF 拍摄时间/视频创建时间（相册优先使用）
    file_location: Optional[str] = None          # 拍摄地点（EXIF GPS / 视频 ISO 6709 坐标文本）
    media_width: Optional[int] = None            # 原始媒体显示宽度（像素），无有效分辨率时为空
    media_height: Optional[int] = None           # 原始媒体显示高度（像素），无有效分辨率时为空
    is_favorite: bool = False                    # 当前用户是否已收藏该媒体
    user_category_id: Optional[int] = None       # 当前媒体归属的用户分类主键，未分类时为空