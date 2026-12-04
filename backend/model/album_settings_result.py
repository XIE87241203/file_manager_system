from dataclasses import dataclass

from backend.setting.setting_models import DEFAULT_FACE_SIMILARITY_THRESHOLD


@dataclass
class AlbumSettingsResult:
    """
    用途：相册设置项的 API 返回数据类
    """
    thumbnail_dir: str = "thumb"                 # 配置的缩略图存储路径（原样返回）
    thumbnail_dir_effective: str = ""            # 解析后的缩略图目录绝对路径
    thumbnail_size: int = 256                    # 全系统统一的缩略图最大边长（像素）
    auto_thumbnail_generation: bool = False       # 建立索引发现新增图片/视频时是否自动加入缩略图生成队列
    auto_face_recognition: bool = False          # 新建索引发现新增图片时是否自动加入人脸识别队列
    face_similarity_threshold: float = DEFAULT_FACE_SIMILARITY_THRESHOLD  # 人物自动匹配的余弦相似度阈值