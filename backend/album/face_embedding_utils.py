from typing import Iterable

import numpy as np

from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils


class FaceEmbeddingUtils:
    """
    用途说明：统一处理 128 维 float32 人脸特征的解码、L2 归一化、余弦相似度和质心计算。
    """

    DIMENSION: int = 128

    @staticmethod
    def normalize(embedding: bytes) -> np.ndarray:
        """
        用途说明：将数据库中的 float32 BLOB 解码为 128 维 L2 归一化向量。
        入参说明：embedding (bytes) - face_embeddings.embedding 或人物质心 BLOB。
        返回值说明：np.ndarray - 长度 128 的 float32 单位向量；零向量返回全零向量。
        """
        vector: np.ndarray = np.frombuffer(embedding, dtype=np.float32)
        if vector.size != FaceEmbeddingUtils.DIMENSION:
            raise ValueError(t('face_person_embedding_dimension_invalid', size=vector.size))
        norm: float = float(np.linalg.norm(vector))
        if norm <= 0.0:
            return np.zeros(FaceEmbeddingUtils.DIMENSION, dtype=np.float32)
        return vector / norm

    @staticmethod
    def cosine(left: bytes, right: bytes) -> float:
        """
        用途说明：计算两个未归一化或已归一化人脸特征的余弦相似度。
        入参说明：left (bytes) - 左侧特征 BLOB；right (bytes) - 右侧特征 BLOB。
        返回值说明：float - 余弦相似度；任一向量无效或为零时返回 -1.0。
        """
        try:
            left_vector: np.ndarray = FaceEmbeddingUtils.normalize(left)
            right_vector: np.ndarray = FaceEmbeddingUtils.normalize(right)
        except (TypeError, ValueError) as e:
            LogUtils.error(t('face_person_embedding_read_failed_log', error=str(e)))
            return -1.0
        return float(np.dot(left_vector, right_vector))

    @staticmethod
    def mean_centroid(embeddings: Iterable[bytes]) -> tuple[bytes, int]:
        """
        用途说明：分批累计归一化人脸特征并生成再次归一化的质心。
        入参说明：embeddings (Iterable[bytes]) - 单个人物的特征 BLOB 迭代器，调用方控制批次大小。
        返回值说明：tuple[bytes, int] - 归一化质心 BLOB 和有效样本数；无样本时 BLOB 为空。
        """
        total: np.ndarray = np.zeros(FaceEmbeddingUtils.DIMENSION, dtype=np.float64)
        count: int = 0
        for embedding in embeddings:
            try:
                vector: np.ndarray = FaceEmbeddingUtils.normalize(embedding)
            except (TypeError, ValueError) as e:
                LogUtils.error(t('face_person_embedding_read_failed_log', error=str(e)))
                continue
            if not np.any(vector):
                continue
            total += vector
            count += 1
        if count == 0:
            return b'', 0
        centroid: np.ndarray = total / float(count)
        centroid_norm: float = float(np.linalg.norm(centroid))
        if centroid_norm > 0.0:
            centroid /= centroid_norm
        return centroid.astype(np.float32).tobytes(), count
