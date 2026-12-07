import os
import sqlite3
from collections import defaultdict
from typing import List, Optional, Set

import cv2
import numpy as np

from backend.album.face_embedding_utils import FaceEmbeddingUtils
from backend.common.file_type_enum import FileType
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.db.db_constants import DBConstants
from backend.db.db_manager import db_manager
from backend.db.processor.face_people_processor import FacePeopleProcessor
from backend.model.db.face_embedding_db_model import FaceEmbeddingDBModel
from backend.model.db.face_person_db_model import FacePersonDBModel
from backend.model.db.face_person_assignment_db_model import FacePersonAssignmentDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.db.photo_category_override_db_model import PhotoCategoryOverrideDBModel
from backend.model.face_people_cluster_info import FacePeopleClusterInfo
from backend.model.face_person_result import (
    FaceFileFaceResult,
    FaceFileResult,
    FacePeopleBatchRenameResult,
    FacePersonCorrectionResult,
    FacePersonResult,
    FacePeoplePageResult,
)
from backend.db.processor.file_index_processor import FileIndexProcessor
from backend.model.cursor_pagination_result import CursorPaginationResult
from backend.model.photo_category_correction_result import PhotoCategoryCorrectionResult
from backend.model.photo_category_batch_correction_result import PhotoCategoryBatchCorrectionResult
from backend.setting.setting_models import DEFAULT_FACE_SIMILARITY_THRESHOLD
from backend.setting.setting_service import settingService


class FacePeopleService:
    """
    用途说明：照片人物分类业务服务，负责旧脸补分组、新脸自动聚类、人工纠错、人物查询和安全头像生成。
    """

    # 自动聚类默认阈值保留给离线分析脚本；正式分组动态读取相册设置，人工纠错样本仍使用固定宽松阈值
    AUTO_MATCH_THRESHOLD: float = DEFAULT_FACE_SIMILARITY_THRESHOLD
    MANUAL_MATCH_THRESHOLD: float = 0.363
    MAX_FACE_RATIO_DIFF: float = 0.06
    AVATAR_MAX_EDGE: int = 256
    AVATAR_PADDING_RATIO: float = 0.15

    @staticmethod
    def display_name(person: FacePersonDBModel) -> str:
        """
        用途说明：生成人物显示名称，用户未命名时使用本地化的默认名称。
        入参说明：person - 人物数据库模型，必须包含有效 id。
        返回值说明：str - 用户名称或“人物+ID”默认名称。
        """
        if person.name and person.name.strip():
            return person.name
        return t('face_person_default_name', person_id=person.id)

    @staticmethod
    def _to_result(person: FacePersonDBModel) -> FacePersonResult:
        """
        用途说明：把人物聚合模型转换为 API 返回模型。
        入参说明：person - 包含有效照片统计和头像字段的人物模型。
        返回值说明：FacePersonResult - 与人物列表契约一致的结果。
        """
        return FacePersonResult(
            id=int(person.id or 0), name=person.name,
            display_name=FacePeopleService.display_name(person),
            photo_count=person.photo_count, face_count=person.face_count,
            is_confirmed=bool(person.is_confirmed),
            avatar_face_id=person.avatar_face_id, avatar_file_path=person.avatar_file_path,
            bbox_x=person.bbox_x, bbox_y=person.bbox_y,
            bbox_width=person.bbox_width, bbox_height=person.bbox_height,
            media_width=person.media_width, media_height=person.media_height
        )

    @staticmethod
    def _find_best_person(face: FaceEmbeddingDBModel, excluded_ids: set[int],
                          conn: sqlite3.Connection,
                          match_threshold: Optional[float] = None) -> tuple[Optional[int], float]:
        """
        用途说明：分批遍历质心候选，寻找余弦与脸型均符合阈值且未被 cannot-link 排除的人物。
        入参说明：
            face - 待分配人脸。
            excluded_ids - 同图自动聚类禁用人物。
            conn - 当前事务连接。
            match_threshold - 自动匹配余弦阈值；None 时读取当前相册设置。
        返回值说明：tuple[Optional[int], float] - 最佳人物 ID 和相似度，无候选时为 (None, -1.0)。
        """
        threshold: float = settingService.get_album_face_similarity_threshold() \
            if match_threshold is None else match_threshold
        best_person_id: Optional[int] = None
        best_score: float = -1.0
        face_ratio: float = face.bbox_width / max(1.0, face.bbox_height)
        after_id: int = 0
        while True:
            candidates: List[FacePersonDBModel] = FacePeopleProcessor.get_centroid_candidates(
                after_id=after_id, limit=FacePeopleProcessor.BATCH_SIZE,
                excluded_ids=excluded_ids, conn=conn
            )
            if not candidates:
                break
            for candidate in candidates:
                if not candidate.centroid:
                    continue
                score: float = FaceEmbeddingUtils.cosine(face.embedding, candidate.centroid)
                ratio_diff: float = abs(face_ratio - candidate.face_ratio)
                if score >= threshold \
                        and ratio_diff <= FacePeopleService.MAX_FACE_RATIO_DIFF and score > best_score:
                    best_score = score
                    best_person_id = int(candidate.id or 0)
            after_id = int(candidates[-1].id or 0)
            if len(candidates) < FacePeopleProcessor.BATCH_SIZE:
                break
        return best_person_id, best_score

    @staticmethod
    def _assign_file_faces(file_path: str, faces: List[FaceEmbeddingDBModel],
                           manual_samples: List[tuple[int, FaceEmbeddingDBModel]],
                           conn: sqlite3.Connection) -> set[int]:
        """
        用途说明：在同一图片内分配新脸：优先继承相似人工样本，其余自动匹配质心并执行 cannot-link。
        入参说明：file_path - 新脸所属图片路径；faces - 一张图的新脸；manual_samples - 重识别前的人工样本及人物 ID 快照；conn - 当前事务连接。
        返回值说明：set[int] - 本图新增或更新映射涉及的人物 ID，供调用方统一重算质心。
        """
        match_threshold: float = settingService.get_album_face_similarity_threshold()
        assignment: type = DBConstants.FacePersonAssignment
        affected_people: set[int] = set()
        # 包含本批已分配人物和前批已分配人物，确保旧脸补分组跨 200 条边界时仍执行 cannot-link。
        automatic_people: set[int] = FacePeopleProcessor.get_assigned_people_by_path(
            file_path, conn=conn
        )
        manual_vectors: List[tuple[int, np.ndarray]] = []
        for manual_person_id, sample in manual_samples:
            try:
                manual_vectors.append((manual_person_id, FaceEmbeddingUtils.normalize(sample.embedding)))
            except (TypeError, ValueError) as e:
                LogUtils.error(t('face_person_embedding_read_failed_log', error=str(e)))
                continue
        for face in faces:
            person_id: Optional[int] = None
            score: float = -1.0
            source: str = assignment.SOURCE_AUTO
            try:
                face_vector: np.ndarray = FaceEmbeddingUtils.normalize(face.embedding)
            except (TypeError, ValueError) as e:
                LogUtils.error(t('face_person_embedding_invalid_log', face_id=face.id, error=str(e)))
                face_vector = np.zeros(FaceEmbeddingUtils.DIMENSION, dtype=np.float32)
            for manual_person_id, manual_vector in manual_vectors:
                manual_score: float = float(np.dot(face_vector, manual_vector))
                if manual_score >= FacePeopleService.MANUAL_MATCH_THRESHOLD and manual_score > score:
                    person_id = manual_person_id
                    score = manual_score
                    source = assignment.SOURCE_MANUAL
            if person_id is None:
                candidate_id: Optional[int]
                candidate_score: float
                candidate_id, candidate_score = FacePeopleService._find_best_person(
                    face, automatic_people, conn, match_threshold
                )
                if candidate_id is not None and candidate_score >= match_threshold:
                    person_id = candidate_id
                    score = candidate_score
                else:
                    person_id = FacePeopleProcessor.create_person(conn=conn)
                    # 新建人物只是候选分组，0 分表示尚无相似度证据，不能伪装成 1.0 的可信匹配。
                    score = 0.0
            # 自动匹配排除本图已分配的任意人物；人工样本继承仍可优先命中同一人物。
            automatic_people.add(person_id)
            FacePeopleProcessor.save_assignment(
                int(face.id or 0), person_id, score, source, conn=conn
            )
            affected_people.add(person_id)
        return affected_people

    @staticmethod
    def assign_saved_faces(file_path: str,
                           manual_samples: List[tuple[int, FaceEmbeddingDBModel]],
                           conn: sqlite3.Connection) -> None:
        """
        用途说明：在保存新人脸的同一事务内完成人物分配，并重算涉及人物的质心和样本统计。
        入参说明：file_path - 新脸所属图片路径；manual_samples - 删除旧脸前保存的人工样本及人物 ID；conn - 当前事务连接。
        返回值说明：无；图片无脸时直接返回，不改变已有映射。
        """
        faces: List[FaceEmbeddingDBModel] = FacePeopleProcessor.get_faces_by_path(file_path, conn=conn)
        if not faces:
            return
        affected_people: set[int] = FacePeopleService._assign_file_faces(
            file_path, faces, manual_samples, conn
        )
        FacePeopleProcessor.recalculate_people(affected_people, conn=conn)

    @staticmethod
    def cluster_unassigned_faces(max_batches: int = 1) -> FacePeopleClusterInfo:
        """
        用途说明：在打开人物列表时按人脸 ID 分批补充分组，单次最多处理指定批次，仅处理有效图片中的旧脸。
        入参说明：max_batches (int) - 单次最多处理的人脸批次数量，默认 1，每批最多 200 条。
        返回值说明：FacePeopleClusterInfo - 本次处理数量及是否可能仍有待分组人脸。
        """
        result: FacePeopleClusterInfo = FacePeopleClusterInfo()
        after_id: int = 0
        try:
            for _ in range(max(1, max_batches)):
                # 先取得写锁再读取待分配脸，避免并发请求读取同一批后互相覆盖归属。
                with db_manager.transaction() as conn:
                    conn.execute('BEGIN IMMEDIATE')
                    faces: List[FaceEmbeddingDBModel] = FacePeopleProcessor.get_unassigned_faces(
                        after_id=after_id, limit=FacePeopleProcessor.BATCH_SIZE, conn=conn
                    )
                    if not faces:
                        result.has_more = False
                        return result
                    grouped: dict[str, List[FaceEmbeddingDBModel]] = defaultdict(list)
                    for face in faces:
                        grouped[face.file_path].append(face)
                    for file_faces in grouped.values():
                        affected_people: set[int] = FacePeopleService._assign_file_faces(
                            file_faces[0].file_path, file_faces, [], conn
                        )
                        FacePeopleProcessor.recalculate_people(affected_people, conn=conn)
                result.processed_faces += len(faces)
                after_id = int(faces[-1].id or 0)
                if len(faces) < FacePeopleProcessor.BATCH_SIZE:
                    return result
                result.has_more = True
        except Exception as e:
            LogUtils.error(t('face_person_cluster_failed_log', error=str(e)))
            raise
        return result

    @staticmethod
    def list_people(after_id: int = 0,
                    limit: int = 100) -> FacePeoplePageResult:
        """
        用途说明：单次最多补分组 200 条旧脸，再分页返回有有效照片的人物。
        入参说明：after_id - 人物游标 ID；limit - 每批数量，限制为 1-500。
        返回值说明：FacePeoplePageResult - 人物游标结果及是否仍有旧脸待处理，供前端继续加载。
        """
        clustered: FacePeopleClusterInfo = FacePeopleService.cluster_unassigned_faces(max_batches=1)
        raw: CursorPaginationResult[FacePersonDBModel] = FacePeopleProcessor.list_active_people(
            after_id=after_id, limit=limit
        )
        return FacePeoplePageResult(
            total=raw.total, list=[FacePeopleService._to_result(item) for item in raw.list],
            limit=raw.limit, sort_by=raw.sort_by, order=raw.order,
            cluster_pending=clustered.has_more
        )

    @staticmethod
    def get_person(person_id: int) -> Optional[FacePersonResult]:
        """
        用途说明：查询具有至少一张有效照片的单个人物。
        入参说明：person_id - 人物 ID。
        返回值说明：Optional[FacePersonResult] - 人物详情，不存在或无有效照片时返回 None。
        """
        person: Optional[FacePersonDBModel] = FacePeopleProcessor.get_active_person(person_id)
        return FacePeopleService._to_result(person) if person else None

    @staticmethod
    def rename_person(person_id: int, name: str) -> Optional[FacePersonResult]:
        """
        用途说明：重命名人物并返回最新详情；若已存在同名有效人物，则在同一事务内把当前人物合并到该人物。
        入参说明：person_id - 人物 ID；name - 已 trim 且长度校验后的名称。
        返回值说明：Optional[FacePersonResult] - 更新或合并后保留人物详情；人物不存在或无有效照片时返回 None。
        """
        if FacePeopleProcessor.get_active_person(person_id) is None:
            return None
        target_id: int = person_id
        with db_manager.transaction() as conn:
            target: Optional[FacePersonDBModel] = FacePeopleProcessor.find_active_person_by_name(
                name, person_id, conn=conn
            )
            if target is not None and target.id:
                if not FacePeopleProcessor.merge_people(person_id, int(target.id), name, conn=conn):
                    return None
                target_id = int(target.id)
            elif not FacePeopleProcessor.rename_person(person_id, name, conn=conn):
                return None
        return FacePeopleService.get_person(target_id)

    @staticmethod
    def batch_rename_people(person_ids: List[int], name: str) -> Optional[FacePeopleBatchRenameResult]:
        """
        用途说明：把多个已选人物分类统一重命名为同一名称；若已存在同名有效人物则合并到该人物，否则合并为一个保留人物。
        入参说明：person_ids - 已选人物 ID 列表，允许重复和无效 ID；name - 已 trim 且长度校验后的目标名称。
        返回值说明：Optional[FacePeopleBatchRenameResult] - 保留人物详情与被合并人物 ID；没有有效人物时返回 None。
        """
        unique_ids: List[int] = []
        seen_ids: Set[int] = set()
        for person_id in person_ids:
            if isinstance(person_id, bool) or not isinstance(person_id, int) or person_id <= 0:
                continue
            if person_id in seen_ids:
                continue
            seen_ids.add(person_id)
            unique_ids.append(person_id)
        if not unique_ids:
            return None
        # 人物目录只允许操作至少有一张有效照片的人物，先过滤已消失或无有效照片的旧 ID。
        active_ids: List[int] = [
            person_id for person_id in unique_ids
            if FacePeopleProcessor.get_active_person(person_id) is not None
        ]
        if not active_ids:
            return None
        target_id: int = 0
        merged_ids: List[int] = []
        with db_manager.transaction() as conn:
            existing: Optional[FacePersonDBModel] = FacePeopleProcessor.find_active_person_by_name(
                name, -1, conn=conn
            )
            if existing is not None and existing.id:
                target_id = int(existing.id)
            else:
                target_id = active_ids[0]
                if not FacePeopleProcessor.rename_person(target_id, name, conn=conn):
                    raise RuntimeError(t('face_person_operation_failed'))
            for source_id in active_ids:
                if source_id == target_id:
                    continue
                if not FacePeopleProcessor.merge_people(source_id, target_id, name, conn=conn):
                    raise RuntimeError(t('face_person_operation_failed'))
                merged_ids.append(source_id)
        person: Optional[FacePersonResult] = FacePeopleService.get_person(target_id)
        if person is None:
            return None
        return FacePeopleBatchRenameResult(person=person, merged_ids=merged_ids)

    @staticmethod
    def get_file_faces(file_path: str) -> Optional[FaceFileResult]:
        """
        用途说明：返回有效已存在图片的人脸列表，旧未分配脸允许人物字段为空。
        入参说明：file_path - 数据库索引中的图片完整路径。
        返回值说明：Optional[FaceFileResult] - 人脸详情；不是有效图片时返回 None。
        """
        if not file_path:
            return None
        from backend.db.db_operations import DBOperations
        file_info: Optional[FileIndexDBModel] = DBOperations.get_file_by_path(file_path)
        if file_info is None or file_info.file_type != FileType.IMAGE.value or file_info.recycle_bin_time:
            return None
        if not os.path.isfile(file_info.file_path):
            return None
        rows: List[dict] = FacePeopleProcessor.get_file_faces(file_path)
        faces: List[FaceFileFaceResult] = []
        for row in rows:
            person_id: Optional[int] = row['person_id']
            person_name: Optional[str] = row['person_name']
            faces.append(FaceFileFaceResult(
                id=int(row['id']), face_index=int(row['face_index']),
                person_id=person_id, person_name=person_name,
                bbox_x=float(row['bbox_x']), bbox_y=float(row['bbox_y']),
                bbox_width=float(row['bbox_width']), bbox_height=float(row['bbox_height']),
                confidence=float(row['confidence'])
            ))
        override: Optional[PhotoCategoryOverrideDBModel] = FileIndexProcessor.get_photo_category_override(
            file_info.file_path
        )
        display_name: Optional[str] = None
        if override is not None and override.category == 'person':
            target: Optional[FacePersonDBModel] = FacePeopleProcessor.get_person(override.person_id)
            if target is not None:
                display_name = FacePeopleService.display_name(target)
        return FaceFileResult(
            file_path=file_path, faces=faces,
            category=override.category if override else None,
            person_id=override.person_id if override else None,
            display_name=display_name
        )

    @staticmethod
    def correct_photo_category(file_path: str, category: str,
                               person_id: Optional[int]) -> Optional[PhotoCategoryCorrectionResult]:
        """
        用途说明：人工修改整张照片分类或恢复自动分类，不覆盖任何人脸识别数据。
        入参说明：file_path (str) - 图片完整路径；category (str) - person/cat/undetected/auto；person_id (Optional[int]) - 人物分类目标。
        返回值说明：Optional[PhotoCategoryCorrectionResult] - 保存后的分类；文件或人物无效时返回 None。
        """
        from backend.db.db_operations import DBOperations
        file_info: Optional[FileIndexDBModel] = DBOperations.get_file_by_path(file_path)
        if file_info is None or file_info.file_type != FileType.IMAGE.value or file_info.recycle_bin_time \
                or not os.path.isfile(file_info.file_path):
            return None
        target: Optional[FacePersonDBModel] = None
        if category == 'person':
            target = FacePeopleProcessor.get_person(person_id)
            if target is None:
                return None
        if category not in ('person', 'cat', 'undetected', 'auto'):
            return None
        FileIndexProcessor.save_photo_category_override(
            file_info.file_path, file_info.file_md5, category,
            person_id if category == 'person' else None
        )
        return PhotoCategoryCorrectionResult(
            file_path=file_info.file_path, category=category,
            person_id=person_id if category == 'person' else None,
            display_name=FacePeopleService.display_name(target) if target else None
        )

    @staticmethod
    def correct_photo_categories(file_paths: List[str], category: str,
                                 person_id: Optional[int]) -> Optional[PhotoCategoryBatchCorrectionResult]:
        """
        用途说明：批量人工修改多张照片的分类，跳过已不存在、非图片或已进入回收站的路径。
        入参说明：file_paths (List[str]) - 待纠错的图片完整路径列表；category (str) - person/cat/undetected/auto；person_id (Optional[int]) - person 分类的目标人物 ID。
        返回值说明：Optional[PhotoCategoryBatchCorrectionResult] - 批量纠错结果（成功数、跳过数、更新路径）；分类或人物无效时返回 None。
        """
        if category not in ('person', 'cat', 'undetected', 'auto'):
            return None
        target: Optional[FacePersonDBModel] = None
        if category == 'person':
            if person_id is None:
                return None
            target = FacePeopleProcessor.get_person(person_id)
            if target is None:
                return None
        unique_paths: List[str] = []
        seen_paths: Set[str] = set()
        for item in file_paths:
            path: str = item.strip()
            if path and path not in seen_paths:
                seen_paths.add(path)
                unique_paths.append(path)
        updated_paths: List[str] = []
        chunk_size: int = 500
        with db_manager.transaction() as conn:
            for start in range(0, len(unique_paths), chunk_size):
                batch: List[str] = unique_paths[start:start + chunk_size]
                rows: List[FileIndexDBModel] = FileIndexProcessor.get_file_indexes_by_paths(batch, conn=conn)
                row_map: dict = {row.file_path: row for row in rows}
                for path in batch:
                    file_info: Optional[FileIndexDBModel] = row_map.get(path)
                    if file_info is None or file_info.file_type != FileType.IMAGE.value \
                            or file_info.recycle_bin_time or not os.path.isfile(file_info.file_path):
                        continue
                    FileIndexProcessor.save_photo_category_override(
                        file_info.file_path, file_info.file_md5, category,
                        person_id if category == 'person' else None, conn=conn
                    )
                    updated_paths.append(file_info.file_path)
        return PhotoCategoryBatchCorrectionResult(
            updated_count=len(updated_paths),
            skipped_count=len(unique_paths) - len(updated_paths),
            category=category,
            person_id=person_id if category == 'person' else None,
            display_name=FacePeopleService.display_name(target) if target else None,
            updated_paths=updated_paths
        )

    @staticmethod
    def correct_face(face_id: int, person_id: int) -> Optional[FacePersonCorrectionResult]:
        """
        用途说明：事务内纠错单张人脸归属，并重算新旧人物的质心和样本统计。
        入参说明：face_id - 有效人脸 ID；person_id - 已存在的目标人物 ID。
        返回值说明：Optional[FacePersonCorrectionResult] - 纠错结果；人脸无效或人物不存在时返回 None。
        """
        assignment: type = DBConstants.FacePersonAssignment
        with db_manager.transaction() as conn:
            face: Optional[FaceEmbeddingDBModel] = FacePeopleProcessor.get_active_face(face_id, conn=conn)
            target: Optional[FacePersonDBModel] = FacePeopleProcessor.get_person(person_id, conn=conn)
            if face is None or target is None:
                return None
            previous: Optional[FacePersonAssignmentDBModel] = FacePeopleProcessor.get_assignment(face_id, conn=conn)
            if previous is not None and previous.person_id == person_id \
                    and previous.source == assignment.SOURCE_MANUAL:
                return FacePersonCorrectionResult(
                    face_id=face_id, person_id=person_id,
                    display_name=FacePeopleService.display_name(target)
                )
            score: float = 1.0
            if target.centroid:
                score = FaceEmbeddingUtils.cosine(face.embedding, target.centroid)
            FacePeopleProcessor.save_assignment(
                face_id, person_id, score, assignment.SOURCE_MANUAL, conn=conn
            )
            affected_people: set[int] = {person_id}
            if previous is not None:
                affected_people.add(previous.person_id)
            FacePeopleProcessor.recalculate_people(affected_people, conn=conn)
        return FacePersonCorrectionResult(
            face_id=face_id, person_id=person_id,
            display_name=FacePeopleService.display_name(target)
        )

    @staticmethod
    def get_avatar(face_id: int) -> Optional[bytes]:
        """
        用途说明：仅根据数据库人脸索引读取原图并生成扩边 15%、最长边 256 的 JPEG 头像。
        入参说明：face_id - 有效人脸 ID；图片路径只来自数据库索引，不接受调用方路径。
        返回值说明：Optional[bytes] - JPEG 二进制；索引无效、文件不存在或图片无法解析时返回 None。
        """
        face: Optional[FaceEmbeddingDBModel] = FacePeopleProcessor.get_active_face(face_id)
        if face is None or not os.path.isfile(face.file_path):
            return None
        try:
            image_buffer: np.ndarray = np.fromfile(face.file_path, dtype=np.uint8)
            image: Optional[np.ndarray] = cv2.imdecode(image_buffer, cv2.IMREAD_COLOR)
            if image is None or image.size == 0:
                return None
            height: int = int(image.shape[0])
            width: int = int(image.shape[1])
            pad_x: float = face.bbox_width * FacePeopleService.AVATAR_PADDING_RATIO
            pad_y: float = face.bbox_height * FacePeopleService.AVATAR_PADDING_RATIO
            left: int = max(0, int(np.floor(face.bbox_x - pad_x)))
            top: int = max(0, int(np.floor(face.bbox_y - pad_y)))
            right: int = min(width, int(np.ceil(face.bbox_x + face.bbox_width + pad_x)))
            bottom: int = min(height, int(np.ceil(face.bbox_y + face.bbox_height + pad_y)))
            if right <= left or bottom <= top:
                return None
            crop: np.ndarray = image[top:bottom, left:right]
            scale: float = FacePeopleService.AVATAR_MAX_EDGE / float(max(crop.shape[0], crop.shape[1]))
            interpolation: int = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
            resized: np.ndarray = cv2.resize(
                crop, (max(1, int(round(crop.shape[1] * scale))),
                       max(1, int(round(crop.shape[0] * scale)))),
                interpolation=interpolation
            )
            success: bool
            encoded: np.ndarray
            success, encoded = cv2.imencode('.jpg', resized, [cv2.IMWRITE_JPEG_QUALITY, 90])
            return encoded.tobytes() if success else None
        except Exception as e:
            LogUtils.error(t('face_person_avatar_failed_log', face_id=face_id, error=str(e)))
            return None
