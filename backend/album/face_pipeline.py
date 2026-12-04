"""人脸识别流水线版本与模型路径常量。"""

# 模型或处理逻辑变化时递增版本，已处理图片会重新进入增量队列
PIPELINE_VERSION: str = 'yunet_2023mar_sface_2021dec_yolox_cat_v6'

# 单批读取的图片数量，避免将整个相册加载到内存
BATCH_SIZE: int = 200

# 检测前缩放图片的最大边长与最大像素数；限制过长边可避免YuNet把局部纹理误检为脸，同时控制内存
DETECTION_MAX_EDGE: int = 1920
DETECTION_MAX_PIXELS: int = 24_000_000

# YuNet 检测阈值与 NMS 阈值
DETECTION_SCORE_THRESHOLD: float = 0.6
DETECTION_NMS_THRESHOLD: float = 0.3

# 高置信人脸直接保留；低置信人脸必须通过水平翻转检测一致性复检
DETECTION_HIGH_CONFIDENCE: float = 0.75
FLIP_MATCH_MIN_IOU: float = 0.5
FLIP_MAX_LANDMARK_ERROR: float = 0.12
FLIP_MIN_FEATURE_SIMILARITY: float = 0.30
FLIP_MAX_CONFIDENCE_DIFF: float = 0.15
