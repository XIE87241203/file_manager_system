from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

from backend.common.i18n_utils import t


@dataclass
class ObjectDetection:
    """用途说明：保存 YOLOX 解码后的单个目标框。"""
    class_id: int
    score: float
    bbox: Tuple[float, float, float, float]


class FaceCandidateFilter:
    """
    用途说明：在人脸特征提取前过滤明显非人物和低质量候选，避免污染人物质心。
    过滤策略：高置信动物框覆盖人脸时否决；画面有猫且没有可信人物框时否决；没有人物目标覆盖时否决；同时检查尺寸、清晰度、姿态和置信度。
    """

    INPUT_SIZE: int = 640
    PERSON_CLASS_ID: int = 0
    CAT_CLASS_ID: int = 15
    CAT_SCORE_THRESHOLD: float = 0.30
    ANIMAL_CLASS_IDS: frozenset[int] = frozenset({14, 15, 16, 17, 18, 19, 20, 21, 22, 23})
    DETECTION_SCORE_THRESHOLD: float = 0.30
    DETECTION_NMS_THRESHOLD: float = 0.45
    ANIMAL_VETO_THRESHOLD: float = 0.30
    ANIMAL_COVERAGE_THRESHOLD: float = 0.60
    PERSON_OVERLAP_THRESHOLD: float = 0.25
    PERSON_CAT_OVERRIDE_SCORE: float = 0.45
    MIN_FACE_EDGE: float = 16.0
    MIN_BLUR_VARIANCE: float = 8.0
    MIN_EYE_RATIO: float = 0.25
    MAX_EYE_RATIO: float = 0.65
    MAX_ROLL_DEGREES: float = 35.0
    MAX_NOSE_OFFSET_RATIO: float = 0.28
    STRIDES: Tuple[int, int, int] = (8, 16, 32)
    NUM_CLASSES: int = 80
    NUM_ANCHORS: int = 8400
    LETTERBOX_VALUE: float = 114.0

    def __init__(self) -> None:
        """
        用途说明：加载随项目分发的 YOLOX-S int8 模型并生成三个尺度的解码网格。
        入参说明：无。
        返回值说明：无；模型缺失或加载失败时抛出异常，由人脸任务统一处理。
        """
        model_path: Path = Path(__file__).with_name('models') / 'object_detection_yolox_2022nov_int8.onnx'
        if not model_path.is_file():
            raise FileNotFoundError(t('face_model_missing', path=str(model_path)))
        # OpenCV 5 的新引擎对部分量化卷积会输出全零，显式使用与 4.x 一致的经典引擎保证结果稳定。
        if hasattr(cv2.dnn, 'ENGINE_CLASSIC'):
            self._network: cv2.dnn.Net = cv2.dnn.readNetFromONNX(
                str(model_path), cv2.dnn.ENGINE_CLASSIC
            )
        else:
            self._network = cv2.dnn.readNet(str(model_path))
        self._network.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self._network.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        grids: List[np.ndarray] = []
        expanded_strides: List[np.ndarray] = []
        for stride in self.STRIDES:
            grid_size: int = self.INPUT_SIZE // stride
            grid_x: np.ndarray
            grid_y: np.ndarray
            grid_x, grid_y = np.meshgrid(
                np.arange(grid_size, dtype=np.float32),
                np.arange(grid_size, dtype=np.float32)
            )
            grids.append(np.stack((grid_x, grid_y), axis=-1).reshape(-1, 2))
            expanded_strides.append(np.full((grid_size * grid_size, 1), float(stride)))
        self._grids: np.ndarray = np.concatenate(grids, axis=0).astype(np.float32)
        self._expanded_strides: np.ndarray = np.concatenate(expanded_strides, axis=0).astype(np.float32)

    def detect(self, image: np.ndarray) -> List[ObjectDetection]:
        """
        用途说明：对整张图片执行一次 YOLOX 推理，返回映射回原图坐标的目标框。
        入参说明：image (np.ndarray) - OpenCV BGR 原图。
        返回值说明：List[ObjectDetection] - 按分数降序排列的人物、动物等目标，数量受 NMS 限制。
        """
        height: int = int(image.shape[0])
        width: int = int(image.shape[1])
        scale: float = min(self.INPUT_SIZE / float(width), self.INPUT_SIZE / float(height))
        resized_width: int = max(1, int(width * scale))
        resized_height: int = max(1, int(height * scale))
        resized: np.ndarray = cv2.resize(image, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
        canvas: np.ndarray = np.full(
            (self.INPUT_SIZE, self.INPUT_SIZE, 3), self.LETTERBOX_VALUE, dtype=np.float32
        )
        canvas[:resized_height, :resized_width] = resized.astype(np.float32)
        rgb: np.ndarray = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
        blob: np.ndarray = rgb.transpose(2, 0, 1)[np.newaxis, :, :, :]
        self._network.setInput(blob)
        outputs: List[np.ndarray] = self._network.forward(self._network.getUnconnectedOutLayersNames())
        output: np.ndarray = np.asarray(outputs[0], dtype=np.float32)
        if output.shape != (1, self.NUM_ANCHORS, 4 + 1 + self.NUM_CLASSES):
            raise RuntimeError(t('face_object_detector_output_invalid'))
        predictions: np.ndarray = output[0].copy()
        predictions[:, :2] = (predictions[:, :2] + self._grids) * self._expanded_strides
        predictions[:, 2:4] = np.exp(predictions[:, 2:4]) * self._expanded_strides

        boxes: np.ndarray = predictions[:, :4]
        boxes_xywh: np.ndarray = boxes.copy()
        boxes_xywh[:, 0] -= boxes[:, 2] * 0.5
        boxes_xywh[:, 1] -= boxes[:, 3] * 0.5
        class_scores: np.ndarray = predictions[:, 4:5] * predictions[:, 5:]
        class_ids: np.ndarray = np.argmax(class_scores, axis=1)
        confidences: np.ndarray = np.max(class_scores, axis=1)

        # 按类别分别做 NMS，避免重叠的人物框把猫框一并抑制，导致猫分类漏检。
        selected_indexes: List[int] = []
        for candidate_class_id in np.unique(class_ids):
            class_indexes: np.ndarray = np.flatnonzero(
                (class_ids == candidate_class_id) & (confidences >= self.DETECTION_SCORE_THRESHOLD)
            )
            if class_indexes.size == 0:
                continue
            kept_indexes: np.ndarray = cv2.dnn.NMSBoxes(
                boxes_xywh[class_indexes].tolist(), confidences[class_indexes].tolist(),
                self.DETECTION_SCORE_THRESHOLD, self.DETECTION_NMS_THRESHOLD
            )
            for local_index in np.asarray(kept_indexes).reshape(-1):
                selected_indexes.append(int(class_indexes[int(np.asarray(local_index).reshape(-1)[0])]))

        detections: List[ObjectDetection] = []
        for index in selected_indexes:
            x: float = float(boxes_xywh[index, 0])
            y: float = float(boxes_xywh[index, 1])
            box_width: float = float(boxes_xywh[index, 2])
            box_height: float = float(boxes_xywh[index, 3])
            bbox: Tuple[float, float, float, float] = (
                max(0.0, x / scale),
                max(0.0, y / scale),
                min(float(width), (x + box_width) / scale),
                min(float(height), (y + box_height) / scale)
            )
            detections.append(ObjectDetection(
                class_id=int(class_ids[index]),
                score=float(confidences[index]),
                bbox=bbox
            ))
        detections.sort(key=lambda item: item.score, reverse=True)
        return detections

    @classmethod
    def count_cats(cls, detections: List[ObjectDetection]) -> int:
        """
        用途说明：统计一次目标检测中达到置信度阈值的猫目标数量。
        入参说明：detections (List[ObjectDetection]) - YOLOX 解码后的目标列表。
        返回值说明：int - 猫目标数量；用于照片分类，不影响人脸候选过滤。
        """
        return sum(
            1 for detection in detections
            if detection.class_id == cls.CAT_CLASS_ID and detection.score >= cls.CAT_SCORE_THRESHOLD
        )

    @staticmethod
    def _intersection_ratio(face_bbox: Tuple[float, float, float, float],
                            object_bbox: Tuple[float, float, float, float]) -> float:
        """
        用途说明：计算目标框覆盖人脸框的面积比例，用于判断动物或人物是否覆盖该候选脸。
        入参说明：face_bbox - 人脸框 (x, y, 宽, 高)；object_bbox - 目标框 (x1, y1, x2, y2)。
        返回值说明：float - 交集面积占人脸面积的比例，范围为 0～1。
        """
        face_x: float
        face_y: float
        face_width: float
        face_height: float
        face_x, face_y, face_width, face_height = face_bbox
        object_x1: float
        object_y1: float
        object_x2: float
        object_y2: float
        object_x1, object_y1, object_x2, object_y2 = object_bbox
        intersection_width: float = max(0.0, min(face_x + face_width, object_x2) - max(face_x, object_x1))
        intersection_height: float = max(0.0, min(face_y + face_height, object_y2) - max(face_y, object_y1))
        face_area: float = max(1.0, face_width * face_height)
        return intersection_width * intersection_height / face_area

    @staticmethod
    def _animal_detection_bbox(object_bbox: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
        """
        用途说明：扩展动物框上方区域，使只检测到猫身体而未覆盖猫头的候选也能被否决。
        入参说明：object_bbox - 动物目标框 (x1, y1, x2, y2)。
        返回值说明：Tuple[float, float, float, float] - 向上扩展一个目标高度、左右扩展 15% 的框。
        """
        object_x1: float
        object_y1: float
        object_x2: float
        object_y2: float
        object_x1, object_y1, object_x2, object_y2 = object_bbox
        object_width: float = max(1.0, object_x2 - object_x1)
        object_height: float = max(1.0, object_y2 - object_y1)
        return (
            object_x1 - object_width * 0.15,
            object_y1 - object_height,
            object_x2 + object_width * 0.15,
            object_y2 + object_height * 0.05
        )

    def rejection_reason(self, image: np.ndarray, detections: List[ObjectDetection],
                         bbox: Tuple[float, float, float, float], landmarks: np.ndarray,
                         confidence: float) -> Optional[str]:
        """
        用途说明：判断单张候选脸是否应被过滤，并返回稳定的过滤原因 key。
        入参说明：
            image (np.ndarray): OpenCV BGR 原图。
            detections (List[ObjectDetection]): 当前图片的 YOLOX 目标。
            bbox (Tuple[float, float, float, float]): 原图人脸框 (x, y, 宽, 高)。
            landmarks (np.ndarray): YuNet 五点关键点，形状为 (5, 2)。
            confidence (float): YuNet 检测置信度。
        返回值说明：Optional[str] - 应过滤时返回 i18n key；通过时返回 None。
        """
        face_width: float = float(bbox[2])
        face_height: float = float(bbox[3])
        if min(face_width, face_height) < self.MIN_FACE_EDGE:
            return 'face_filter_too_small'
        if confidence < 0.60:
            return 'face_filter_low_confidence'

        left: int = max(0, int(np.floor(bbox[0])))
        top: int = max(0, int(np.floor(bbox[1])))
        right: int = min(int(image.shape[1]), int(np.ceil(bbox[0] + face_width)))
        bottom: int = min(int(image.shape[0]), int(np.ceil(bbox[1] + face_height)))
        if right <= left or bottom <= top:
            return 'face_filter_invalid_crop'
        gray: np.ndarray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
        blur_variance: float = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if blur_variance < self.MIN_BLUR_VARIANCE:
            return 'face_filter_blurry'

        left_eye: np.ndarray = landmarks[0]
        right_eye: np.ndarray = landmarks[1]
        eye_distance: float = float(np.linalg.norm(right_eye - left_eye))
        eye_ratio: float = eye_distance / max(1.0, face_width)
        if eye_ratio < self.MIN_EYE_RATIO or eye_ratio > self.MAX_EYE_RATIO:
            return 'face_filter_bad_landmarks'
        roll: float = abs(float(np.degrees(np.arctan2(right_eye[1] - left_eye[1], right_eye[0] - left_eye[0]))))
        if roll > self.MAX_ROLL_DEGREES:
            return 'face_filter_bad_pose'
        nose_offset: float = abs(float((landmarks[2, 0] - (left_eye[0] + right_eye[0]) * 0.5) / max(1.0, face_width)))
        if nose_offset > self.MAX_NOSE_OFFSET_RATIO:
            return 'face_filter_bad_pose'

        has_person: bool = False
        has_strong_person: bool = False
        has_cat: bool = False
        for detection in detections:
            coverage: float = self._intersection_ratio(bbox, detection.bbox)
            animal_coverage: float = self._intersection_ratio(
                bbox, self._animal_detection_bbox(detection.bbox)
            )
            if detection.class_id in self.ANIMAL_CLASS_IDS \
                    and detection.score >= self.ANIMAL_VETO_THRESHOLD \
                    and max(coverage, animal_coverage) >= self.ANIMAL_COVERAGE_THRESHOLD:
                return 'face_filter_animal'
            if detection.class_id == self.CAT_CLASS_ID \
                    and detection.score >= self.CAT_SCORE_THRESHOLD:
                has_cat = True
            if detection.class_id == self.PERSON_CLASS_ID \
                    and detection.score >= self.DETECTION_SCORE_THRESHOLD \
                    and coverage >= self.PERSON_OVERLAP_THRESHOLD:
                has_person = True
                if detection.score >= self.PERSON_CAT_OVERRIDE_SCORE:
                    has_strong_person = True
        # 猫脸很容易被 YuNet 当成人脸；同一画面没有可信人物框时，不把任何候选脸写入人物库。
        if has_cat and not has_strong_person:
            return 'face_filter_animal'
        # YuNet 会把猫脸、玩偶和墙面图案误当成人脸；没有可信人物目标覆盖时统一否决，避免污染人物库。
        if not has_person:
            return 'face_filter_no_person'
        return None
