from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Dict, List, Optional, Tuple, Type

import cv2
import numpy as np

from backend.album.face_candidate_filter import FaceCandidateFilter
from backend.album.face_pipeline import (
    DETECTION_HIGH_CONFIDENCE,
    DETECTION_MAX_EDGE,
    DETECTION_MAX_PIXELS,
    DETECTION_NMS_THRESHOLD,
    DETECTION_SCORE_THRESHOLD,
    FLIP_MATCH_MIN_IOU,
    FLIP_MAX_CONFIDENCE_DIFF,
    FLIP_MAX_LANDMARK_ERROR,
    FLIP_MIN_FEATURE_SIMILARITY,
    PIPELINE_VERSION
)
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.model.db.face_embedding_db_model import FaceEmbeddingDBModel
from backend.model.face_recognition_info import FaceRecognitionInfo


@dataclass
class _FaceCandidate:
    """用途说明：保存一次 YuNet 检测候选；入参说明：由检测结果转换；返回值说明：原图坐标人脸候选。"""
    bbox: Tuple[float, float, float, float]
    landmarks: np.ndarray
    flip_landmarks: Optional[np.ndarray]
    confidence: float


class FaceRecognitionEngine:
    """
    用途说明：封装 OpenCV YuNet 人脸检测、SFace 特征提取与 YOLOX 猫目标计数，仅由单个人脸任务线程调用。
    资源说明：进入上下文时加载模型并临时将 OpenCV 推理线程限制为 1，退出时释放模型并恢复线程数。
    """

    ALIGN_TEMPLATE: np.ndarray = np.array([
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ], dtype=np.float32)

    def __init__(self) -> None:
        """
        用途说明：加载随项目分发的 YuNet、SFace 与 YOLOX ONNX 模型。
        入参说明：无
        返回值说明：无；模型缺失或 OpenCV 不支持时抛出异常，由任务层记录并转为错误状态。
        """
        model_dir: Path = Path(__file__).with_name('models')
        detector_path: Path = model_dir / 'face_detection_yunet_2023mar.onnx'
        recognizer_path: Path = model_dir / 'face_recognition_sface_2021dec.onnx'
        for model_path in (detector_path, recognizer_path):
            if not model_path.is_file():
                raise FileNotFoundError(t('face_model_missing', path=str(model_path)))

        self._previous_num_threads: int = cv2.getNumThreads()
        cv2.setNumThreads(1)
        try:
            self._detector: Optional[cv2.FaceDetectorYN] = cv2.FaceDetectorYN.create(
                str(detector_path),
                '',
                (320, 320),
                DETECTION_SCORE_THRESHOLD,
                DETECTION_NMS_THRESHOLD,
                5000,
                cv2.dnn.DNN_BACKEND_OPENCV,
                cv2.dnn.DNN_TARGET_CPU
            )
            self._recognizer: Optional[cv2.FaceRecognizerSF] = cv2.FaceRecognizerSF.create(
                str(recognizer_path),
                ''
            )
            self._candidate_filter: Optional[FaceCandidateFilter] = FaceCandidateFilter()
        except Exception:
            self._detector = None
            self._recognizer = None
            self._candidate_filter = None
            cv2.setNumThreads(self._previous_num_threads)
            raise

    def __enter__(self) -> 'FaceRecognitionEngine':
        """用途说明：返回已加载模型的引擎；入参说明：无；返回值说明：FaceRecognitionEngine 实例。"""
        return self

    def __exit__(self, exc_type: Optional[Type[BaseException]],
                 exc_value: Optional[BaseException],
                 traceback: Optional[TracebackType]) -> bool:
        """用途说明：释放模型并恢复 OpenCV 线程数；入参说明：异常上下文；返回值说明：False，不吞掉异常。"""
        self.close()
        return False

    def close(self) -> None:
        """
        用途说明：释放 YuNet、SFace 与 YOLOX 模型，并恢复进入引擎前的 OpenCV 线程数。
        入参说明：无
        返回值说明：无
        """
        self._detector = None
        self._recognizer = None
        self._candidate_filter = None
        cv2.setNumThreads(self._previous_num_threads)

    def _detect_candidates(self, image: np.ndarray) -> List[_FaceCandidate]:
        """
        用途说明：按统一尺寸执行 YuNet 检测，并把缩放坐标还原到输入原图。
        入参说明：image - BGR 原图数组。
        返回值说明：List[_FaceCandidate] - 按检测顺序排列的候选，无脸时为空列表。
        """
        if self._detector is None:
            raise RuntimeError(t('face_engine_not_ready'))
        height: int = int(image.shape[0])
        width: int = int(image.shape[1])
        edge_scale: float = DETECTION_MAX_EDGE / float(max(width, height))
        pixel_scale: float = np.sqrt(DETECTION_MAX_PIXELS / float(width * height))
        scale: float = min(1.0, edge_scale, pixel_scale)
        if scale < 1.0:
            detection_image: np.ndarray = cv2.resize(
                image,
                (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                interpolation=cv2.INTER_AREA
            )
        else:
            detection_image = image
        self._detector.setInputSize((int(detection_image.shape[1]), int(detection_image.shape[0])))
        detection_result: Any = self._detector.detect(detection_image)
        detections: Optional[np.ndarray]
        if isinstance(detection_result, tuple):
            detections = detection_result[1] if len(detection_result) > 1 else None
        else:
            detections = detection_result
        if detections is None or len(detections) == 0:
            return []
        candidates: List[_FaceCandidate] = []
        inverse_scale: float = 1.0 / scale
        for row in detections:
            values: np.ndarray = np.asarray(row, dtype=np.float32).reshape(-1)
            bbox_x: float = max(0.0, min(float(values[0]) * inverse_scale, float(max(0, width - 1))))
            bbox_y: float = max(0.0, min(float(values[1]) * inverse_scale, float(max(0, height - 1))))
            bbox_width: float = max(1.0, min(float(values[2]) * inverse_scale, float(width) - bbox_x))
            bbox_height: float = max(1.0, min(float(values[3]) * inverse_scale, float(height) - bbox_y))
            candidates.append(_FaceCandidate(
                bbox=(bbox_x, bbox_y, bbox_width, bbox_height),
                landmarks=values[4:14].reshape(5, 2).copy() * inverse_scale,
                flip_landmarks=None,
                confidence=float(values[14])
            ))
        return candidates

    @staticmethod
    def _bbox_iou(left: Tuple[float, float, float, float],
                  right: Tuple[float, float, float, float]) -> float:
        """
        用途说明：计算两个 xywh 人脸框的交并比。
        入参说明：left、right - 同一原图坐标系中的人脸框。
        返回值说明：float - 0 到 1 的交并比。
        """
        left_x: float
        left_y: float
        left_width: float
        left_height: float
        right_x: float
        right_y: float
        right_width: float
        right_height: float
        left_x, left_y, left_width, left_height = left
        right_x, right_y, right_width, right_height = right
        intersection_width: float = max(0.0, min(left_x + left_width, right_x + right_width) - max(left_x, right_x))
        intersection_height: float = max(0.0, min(left_y + left_height, right_y + right_height) - max(left_y, right_y))
        intersection: float = intersection_width * intersection_height
        union: float = left_width * left_height + right_width * right_height - intersection
        return intersection / max(1.0, union)

    def _mirror_candidate(self, candidate: _FaceCandidate, width: int) -> _FaceCandidate:
        """
        用途说明：把翻转图候选映射回原图坐标，并恢复左右眼、左右嘴角的五点顺序。
        入参说明：candidate - 翻转图检测候选；width - 原图宽度。
        返回值说明：_FaceCandidate - 镜像回原图的候选，保留翻转图关键点供对齐使用。
        """
        bbox_x: float
        bbox_y: float
        bbox_width: float
        bbox_height: float
        bbox_x, bbox_y, bbox_width, bbox_height = candidate.bbox
        landmarks: np.ndarray = candidate.landmarks.copy()
        landmarks[:, 0] = float(width - 1) - landmarks[:, 0]
        landmarks = landmarks[[1, 0, 2, 4, 3]]
        return _FaceCandidate(
            bbox=(float(width) - bbox_x - bbox_width, bbox_y, bbox_width, bbox_height),
            landmarks=landmarks,
            flip_landmarks=candidate.landmarks.copy(),
            confidence=candidate.confidence
        )

    @staticmethod
    def _align_face(image: np.ndarray, landmarks: np.ndarray) -> np.ndarray:
        """
        用途说明：用五点相似变换生成 SFace 所需的 112×112 对齐脸，避开当前 OpenCV 版本 alignCrop 的异常输出。
        入参说明：image - BGR 原图；landmarks - YuNet 五点关键点，形状为 (5, 2)。
        返回值说明：np.ndarray - 112×112 BGR 对齐图；五点退化或变换失败时抛出异常。
        """
        transform: np.ndarray
        inliers: np.ndarray
        transform, inliers = cv2.estimateAffinePartial2D(
            np.asarray(landmarks, dtype=np.float32), FaceRecognitionEngine.ALIGN_TEMPLATE,
            method=cv2.LMEDS
        )
        if transform is None or inliers is None or int(inliers.sum()) < 3:
            raise RuntimeError(t('face_alignment_failed'))
        return cv2.warpAffine(
            image, transform, (112, 112), flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
        )

    def _passes_flip_check(self, flipped: np.ndarray,
                           candidate: _FaceCandidate, mirrored_candidates: List[_FaceCandidate],
                           embedding: np.ndarray) -> bool:
        """
        用途说明：用镜像框、五点误差和翻转特征共同复检低置信候选，过滤手部与纹理误检。
        入参说明：flipped - 水平翻转图；candidate - 原图候选；mirrored_candidates - 翻转候选；embedding - 原图特征。
        返回值说明：bool - 存在位置一致且翻转特征相似的对应候选时返回 True。
        """
        if self._recognizer is None:
            return False
        original_vector: np.ndarray = np.asarray(embedding, dtype=np.float32).reshape(-1).copy()
        original_norm: float = float(np.linalg.norm(original_vector))
        if original_norm <= 1e-12:
            return False
        best_mirrored: Optional[_FaceCandidate] = None
        best_landmark_error: float = float('inf')
        for mirrored in mirrored_candidates:
            if self._bbox_iou(candidate.bbox, mirrored.bbox) < FLIP_MATCH_MIN_IOU:
                continue
            if abs(candidate.confidence - mirrored.confidence) > FLIP_MAX_CONFIDENCE_DIFF:
                continue
            landmark_error: float = float(np.mean(np.linalg.norm(
                candidate.landmarks - mirrored.landmarks, axis=1
            ))) / max(1.0, min(candidate.bbox[2], candidate.bbox[3]))
            if landmark_error <= FLIP_MAX_LANDMARK_ERROR and landmark_error < best_landmark_error:
                best_mirrored = mirrored
                best_landmark_error = landmark_error
        if best_mirrored is None or best_mirrored.flip_landmarks is None:
            return False
        aligned: np.ndarray = self._align_face(flipped, best_mirrored.flip_landmarks)
        feature: Optional[np.ndarray] = self._recognizer.feature(aligned)
        if feature is None:
            return False
        mirrored_vector: np.ndarray = np.asarray(feature, dtype=np.float32).reshape(-1)
        mirrored_norm: float = float(np.linalg.norm(mirrored_vector))
        if mirrored_norm <= 1e-12:
            return False
        similarity: float = float(np.dot(original_vector, mirrored_vector) / (original_norm * mirrored_norm))
        return similarity >= FLIP_MIN_FEATURE_SIMILARITY

    def recognize(self, file_path: str, file_md5: str) -> FaceRecognitionInfo:
        """
        用途说明：识别单张图片中的全部人脸和猫目标，返回一人一条的 128 维 SFace 特征及猫数量。
        入参说明：
            file_path (str): 图片完整路径，支持 Windows 中文路径。
            file_md5 (str): 文件索引中的内容标识。
        返回值说明：FaceRecognitionInfo - 过滤后的人脸列表与猫目标数量；无脸或无猫时对应字段为空或 0。
        """
        if self._detector is None or self._recognizer is None or self._candidate_filter is None:
            raise RuntimeError(t('face_engine_not_ready'))

        image_buffer: np.ndarray = np.fromfile(file_path, dtype=np.uint8)
        image: Optional[np.ndarray] = cv2.imdecode(image_buffer, cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            raise ValueError(t('face_image_decode_failed', path=file_path))

        width: int = int(image.shape[1])
        candidates: List[_FaceCandidate] = self._detect_candidates(image)
        processed_candidates: List[tuple[_FaceCandidate, Optional[np.ndarray]]] = []
        rejected: Dict[str, int] = {}
        flipped: Optional[np.ndarray] = None
        mirrored_candidates: List[_FaceCandidate] = []
        # 先在 YOLOX 推理前完成全部 SFace 对齐与特征提取，避免当前 OpenCV 版本中目标检测影响后续对齐结果。
        for candidate in candidates:
            aligned_face: np.ndarray = self._align_face(image, candidate.landmarks)
            feature: Optional[np.ndarray] = self._recognizer.feature(aligned_face)
            if feature is None:
                raise RuntimeError(t('face_feature_extract_failed', path=file_path))
            embedding: np.ndarray = np.asarray(feature, dtype=np.float32).reshape(-1).copy()
            if embedding.size != 128:
                raise RuntimeError(t('face_feature_dimension_invalid', size=embedding.size))
            if candidate.confidence < DETECTION_HIGH_CONFIDENCE:
                if flipped is None:
                    flipped = cv2.flip(image, 1)
                    mirrored_candidates = [
                        self._mirror_candidate(item, width)
                        for item in self._detect_candidates(flipped)
                    ]
                if not self._passes_flip_check(
                    flipped, candidate, mirrored_candidates, embedding
                ):
                    rejected['face_filter_flip_inconsistent'] = rejected.get('face_filter_flip_inconsistent', 0) + 1
                    embedding = None
            processed_candidates.append((candidate, embedding))

        object_detections = self._candidate_filter.detect(image)
        cat_count: int = self._candidate_filter.count_cats(object_detections)
        faces: List[FaceEmbeddingDBModel] = []
        for candidate, embedding in processed_candidates:
            if embedding is None:
                continue
            rejection_reason: Optional[str] = self._candidate_filter.rejection_reason(
                image, object_detections, candidate.bbox, candidate.landmarks, candidate.confidence
            )
            if rejection_reason is not None:
                rejected[rejection_reason] = rejected.get(rejection_reason, 0) + 1
                continue
            bbox_x: float
            bbox_y: float
            bbox_width: float
            bbox_height: float
            bbox_x, bbox_y, bbox_width, bbox_height = candidate.bbox
            faces.append(FaceEmbeddingDBModel(
                file_path=file_path,
                file_md5=file_md5,
                face_index=len(faces),
                bbox_x=bbox_x,
                bbox_y=bbox_y,
                bbox_width=bbox_width,
                bbox_height=bbox_height,
                confidence=candidate.confidence,
                embedding=embedding.tobytes(),
                pipeline_version=PIPELINE_VERSION
            ))
        if rejected:
            LogUtils.info(t('face_candidates_filtered_log', path=file_path,
                            kept=len(faces), rejected=sum(rejected.values()),
                            details=', '.join(f'{key}:{value}' for key, value in sorted(rejected.items()))))
        return FaceRecognitionInfo(faces=faces, cat_count=cat_count)
