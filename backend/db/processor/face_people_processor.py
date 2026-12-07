import sqlite3
from contextlib import nullcontext
from typing import Iterable, List, Optional

from backend.album.face_embedding_utils import FaceEmbeddingUtils
from backend.album.face_pipeline import PIPELINE_VERSION
from backend.common.file_type_enum import FileType
from backend.common.i18n_utils import t
from backend.db.db_constants import DBConstants
from backend.db.db_manager import db_manager
from backend.db.processor.base_db_processor import BaseDBProcessor
from backend.model.db.face_embedding_db_model import FaceEmbeddingDBModel
from backend.model.db.face_person_assignment_db_model import FacePersonAssignmentDBModel
from backend.model.db.face_person_db_model import FacePersonDBModel
from backend.model.cursor_pagination_result import CursorPaginationResult


class FacePeopleProcessor(BaseDBProcessor):
    """
    用途说明：人物与人脸归属数据处理器，提供分批聚类输入、质心维护、有效照片统计和映射清理。
    内存约束：未分配脸和质心候选单批最多 200 条，质心重算按人脸 ID 分页，不加载全表。
    """

    BATCH_SIZE: int = 200

    @staticmethod
    def get_unassigned_faces(after_id: int = 0, limit: int = BATCH_SIZE,
                             conn: Optional[sqlite3.Connection] = None) -> List[FaceEmbeddingDBModel]:
        """
        用途说明：按人脸 ID 游标读取路径与 MD5 均匹配当前有效索引、且属于当前流水线的旧脸。
        入参说明：after_id (int) - 上一批最后人脸 ID；limit (int) - 单批数量；conn - 可选事务连接。
        返回值说明：List[FaceEmbeddingDBModel] - 按 ID 升序排列的待分组人脸。
        """
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        assignment: type = DBConstants.FacePersonAssignment
        query: str = f"""
            SELECT fe.* FROM {face.TABLE_NAME} fe
            INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH}
              AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5}
            LEFT JOIN {assignment.TABLE_NAME} a ON a.{assignment.COL_FACE_ID} = fe.{face.COL_ID}
            WHERE fe.{face.COL_ID} > ? AND a.{assignment.COL_FACE_ID} IS NULL
              AND fe.{face.COL_PIPELINE_VERSION} = ?
              AND f.{file_index.COL_FILE_TYPE} = ? AND {file_index.active_condition('f')}
            ORDER BY fe.{face.COL_ID} ASC LIMIT ?
        """
        rows: List[dict] = BaseDBProcessor._execute(
            query, (after_id, PIPELINE_VERSION, FileType.IMAGE.value, limit), is_query=True, conn=conn
        )
        return [FaceEmbeddingDBModel(**row) for row in rows]

    @staticmethod
    def clear_outdated_auto_assignments(conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：分批清除旧流水线的自动人物归属，保留人工纠错并重算受影响人物质心。
        入参说明：conn - 可选事务连接；流水线版本固定取当前 PIPELINE_VERSION。
        返回值说明：int - 清除的自动归属数量；单批最多 200 条，不将全表加载到内存。
        """
        face: type = DBConstants.FaceEmbedding
        assignment: type = DBConstants.FacePersonAssignment
        deleted: int = 0
        after_id: int = 0
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            if conn is None:
                tx.execute('BEGIN IMMEDIATE')
            while True:
                rows: List[dict] = BaseDBProcessor._execute(
                    f"SELECT a.{assignment.COL_FACE_ID} AS face_id, "
                    f"a.{assignment.COL_PERSON_ID} AS person_id FROM {assignment.TABLE_NAME} a "
                    f"INNER JOIN {face.TABLE_NAME} fe ON fe.{face.COL_ID} = a.{assignment.COL_FACE_ID} "
                    f"WHERE a.{assignment.COL_FACE_ID} > ? AND a.{assignment.COL_SOURCE} = ? "
                    f"AND fe.{face.COL_PIPELINE_VERSION} <> ? "
                    f"ORDER BY a.{assignment.COL_FACE_ID} ASC LIMIT ?",
                    (after_id, assignment.SOURCE_AUTO, PIPELINE_VERSION, FacePeopleProcessor.BATCH_SIZE),
                    is_query=True, conn=tx
                )
                if not rows:
                    break
                face_ids: List[int] = [int(row['face_id']) for row in rows]
                affected_people: set[int] = {int(row['person_id']) for row in rows}
                placeholders: str = ','.join('?' for _ in face_ids)
                deleted += BaseDBProcessor._execute(
                    f"DELETE FROM {assignment.TABLE_NAME} WHERE {assignment.COL_FACE_ID} IN ({placeholders}) "
                    f"AND {assignment.COL_SOURCE} = ?",
                    tuple(face_ids + [assignment.SOURCE_AUTO]), conn=tx
                )
                FacePeopleProcessor.recalculate_people(affected_people, conn=tx)
                after_id = face_ids[-1]
                if len(rows) < FacePeopleProcessor.BATCH_SIZE:
                    break
        return deleted

    @staticmethod
    def get_faces_by_path(file_path: str,
                          conn: Optional[sqlite3.Connection] = None) -> List[FaceEmbeddingDBModel]:
        """
        用途说明：读取一张图片已保存的全部人脸，用于保存新结果后建立映射。
        入参说明：file_path (str) - 图片完整路径；conn - 可选事务连接。
        返回值说明：List[FaceEmbeddingDBModel] - 按 face_index 和 ID 升序排列的人脸。
        """
        face: type = DBConstants.FaceEmbedding
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {face.TABLE_NAME} WHERE {face.COL_FILE_PATH} = ? "
            f"ORDER BY {face.COL_FACE_INDEX} ASC, {face.COL_ID} ASC",
            (file_path,), is_query=True, conn=conn
        )
        return [FaceEmbeddingDBModel(**row) for row in rows]

    @staticmethod
    def get_manual_faces_by_path(file_path: str,
                                 conn: Optional[sqlite3.Connection] = None) -> List[FaceEmbeddingDBModel]:
        """
        用途说明：在重识别删除旧脸前读取当前内容的人工纠错样本，供新特征继承归属。
        入参说明：file_path (str) - 图片完整路径；conn - 可选事务连接。
        返回值说明：List[FaceEmbeddingDBModel] - 该图片 source=manual 的人脸样本。
        """
        face: type = DBConstants.FaceEmbedding
        assignment: type = DBConstants.FacePersonAssignment
        file_index: type = DBConstants.FileIndex
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT fe.* FROM {face.TABLE_NAME} fe "
            f"INNER JOIN {assignment.TABLE_NAME} a ON a.{assignment.COL_FACE_ID} = fe.{face.COL_ID} "
            f"INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
            f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
            f"WHERE fe.{face.COL_FILE_PATH} = ? AND a.{assignment.COL_SOURCE} = ?",
            (file_path, assignment.SOURCE_MANUAL), is_query=True, conn=conn
        )
        return [FaceEmbeddingDBModel(**row) for row in rows]

    @staticmethod
    def get_assigned_people_by_path(file_path: str,
                                    conn: Optional[sqlite3.Connection] = None) -> set[int]:
        """
        用途说明：读取同一图片当前内容已分配的人物 ID，使跨批次补分组仍能执行 cannot-link。
        入参说明：file_path (str) - 图片完整路径；conn - 可选事务连接。
        返回值说明：set[int] - 该图片已有人物归属的去重集合。
        """
        face: type = DBConstants.FaceEmbedding
        assignment: type = DBConstants.FacePersonAssignment
        file_index: type = DBConstants.FileIndex
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT DISTINCT a.{assignment.COL_PERSON_ID} AS person_id "
            f"FROM {assignment.TABLE_NAME} a INNER JOIN {face.TABLE_NAME} fe "
            f"ON fe.{face.COL_ID} = a.{assignment.COL_FACE_ID} "
            f"INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
            f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
            f"WHERE fe.{face.COL_FILE_PATH} = ?",
            (file_path,), is_query=True, conn=conn
        )
        return {int(row['person_id']) for row in rows}

    @staticmethod
    def get_centroid_candidates(after_id: int = 0, limit: int = BATCH_SIZE,
                                excluded_ids: Optional[set[int]] = None,
                                conn: Optional[sqlite3.Connection] = None) -> List[FacePersonDBModel]:
        """
        用途说明：分批读取可用于自动匹配的人物质心候选，并聚合当前内容的人脸宽高比。
        入参说明：after_id (int) - 上一批人物 ID；limit (int) - 单批数量；excluded_ids - cannot-link 人物集合；conn - 事务连接。
        返回值说明：List[FacePersonDBModel] - 按人物 ID 升序排列且具有有效质心的候选，face_ratio 为平均脸型比例。
        """
        people: type = DBConstants.FacePerson
        assignment: type = DBConstants.FacePersonAssignment
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        excluded: set[int] = excluded_ids or set()
        query: str = (
            f"SELECT p.*, stats.face_ratio FROM {people.TABLE_NAME} p "
            f"LEFT JOIN (SELECT a.{assignment.COL_PERSON_ID} AS person_id, "
            f"AVG(CASE WHEN fe.{face.COL_BBOX_HEIGHT} > 0 THEN "
            f"fe.{face.COL_BBOX_WIDTH} * 1.0 / fe.{face.COL_BBOX_HEIGHT} ELSE 0 END) AS face_ratio "
            f"FROM {assignment.TABLE_NAME} a INNER JOIN {face.TABLE_NAME} fe "
            f"ON fe.{face.COL_ID} = a.{assignment.COL_FACE_ID} "
            f"INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
            f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
            f"GROUP BY a.{assignment.COL_PERSON_ID}) stats ON stats.person_id = p.{people.COL_ID} "
            f"WHERE p.{people.COL_ID} > ? AND p.{people.COL_CENTROID} IS NOT NULL"
        )
        params: List[object] = [after_id]
        if excluded:
            placeholders: str = ','.join('?' for _ in excluded)
            query += f" AND p.{people.COL_ID} NOT IN ({placeholders})"
            params.extend(sorted(excluded))
        query += f" ORDER BY p.{people.COL_ID} ASC LIMIT ?"
        params.append(max(1, limit))
        rows: List[dict] = BaseDBProcessor._execute(
            query, tuple(params), is_query=True, conn=conn
        )
        return [FacePersonDBModel(**row) for row in rows]

    @staticmethod
    def create_person(conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：创建一个尚未命名的人物，初始质心为空。
        入参说明：conn - 可选外部事务连接。
        返回值说明：int - 新人物自增主键。
        """
        people: type = DBConstants.FacePerson
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            BaseDBProcessor._execute(
                f"INSERT INTO {people.TABLE_NAME} ({people.COL_SAMPLE_COUNT}) VALUES (0)", conn=tx
            )
            row: Optional[dict] = BaseDBProcessor._execute(
                "SELECT last_insert_rowid() AS id", is_query=True, fetch_one=True, conn=tx
            )
        return int(row['id']) if row else 0

    @staticmethod
    def save_assignment(face_id: int, person_id: int, score: float, source: str,
                        conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：新增或覆盖单张人脸的人物归属，保留人工来源语义。
        入参说明：face_id - 人脸 ID；person_id - 人物 ID；score - 余弦相似度；source - auto/manual；conn - 事务连接。
        返回值说明：bool - 映射是否写入成功；人工来源同时确认目标人物。
        """
        assignment: type = DBConstants.FacePersonAssignment
        people: type = DBConstants.FacePerson
        query: str = f"""
            INSERT INTO {assignment.TABLE_NAME} (
                {assignment.COL_FACE_ID}, {assignment.COL_PERSON_ID}, {assignment.COL_SCORE},
                {assignment.COL_SOURCE}, {assignment.COL_ASSIGNED_AT}
            ) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT({assignment.COL_FACE_ID}) DO UPDATE SET
                {assignment.COL_PERSON_ID} = excluded.{assignment.COL_PERSON_ID},
                {assignment.COL_SCORE} = excluded.{assignment.COL_SCORE},
                {assignment.COL_SOURCE} = excluded.{assignment.COL_SOURCE},
                {assignment.COL_ASSIGNED_AT} = CURRENT_TIMESTAMP
        """
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            BaseDBProcessor._execute(
                query, (face_id, person_id, score, source), conn=tx
            )
            if source == assignment.SOURCE_MANUAL:
                BaseDBProcessor._execute(
                    f"UPDATE {people.TABLE_NAME} SET {people.COL_IS_CONFIRMED} = 1, "
                    f"{people.COL_UPDATED_AT} = CURRENT_TIMESTAMP WHERE {people.COL_ID} = ?",
                    (person_id,), conn=tx
                )
        return True

    @staticmethod
    def get_assignment(face_id: int,
                       conn: Optional[sqlite3.Connection] = None) -> Optional[FacePersonAssignmentDBModel]:
        """
        用途说明：查询单张人脸当前的人物映射。
        入参说明：face_id - 人脸 ID；conn - 可选事务连接。
        返回值说明：Optional[FacePersonAssignmentDBModel] - 映射模型，未分配时返回 None。
        """
        assignment: type = DBConstants.FacePersonAssignment
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {assignment.TABLE_NAME} WHERE {assignment.COL_FACE_ID} = ?",
            (face_id,), is_query=True, fetch_one=True, conn=conn
        )
        return FacePersonAssignmentDBModel(**row) if row else None

    @staticmethod
    def get_person(person_id: int,
                   conn: Optional[sqlite3.Connection] = None) -> Optional[FacePersonDBModel]:
        """
        用途说明：按主键读取人物基础信息。
        入参说明：person_id - 人物 ID；conn - 可选事务连接。
        返回值说明：Optional[FacePersonDBModel] - 人物模型，不存在时返回 None。
        """
        people: type = DBConstants.FacePerson
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {people.TABLE_NAME} WHERE {people.COL_ID} = ?",
            (person_id,), is_query=True, fetch_one=True, conn=conn
        )
        return FacePersonDBModel(**row) if row else None

    @staticmethod
    def rename_person(person_id: int, name: str,
                      conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：更新人物名称并刷新更新时间。
        入参说明：person_id - 人物 ID；name - 已校验的名称；conn - 可选事务连接。
        返回值说明：bool - 是否更新到人物记录。
        """
        people: type = DBConstants.FacePerson
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            affected: int = BaseDBProcessor._execute(
                f"UPDATE {people.TABLE_NAME} SET {people.COL_NAME} = ?, "
                f"{people.COL_IS_CONFIRMED} = 1, {people.COL_UPDATED_AT} = CURRENT_TIMESTAMP "
                f"WHERE {people.COL_ID} = ?",
                (name, person_id), conn=tx
            )
        return affected > 0

    @staticmethod
    def find_active_person_by_name(name: str, exclude_id: int,
                                   conn: Optional[sqlite3.Connection] = None) -> Optional[FacePersonDBModel]:
        """
        用途说明：在人物目录可见人物中查找同名的其他有效人物，作为重命名合并目标。
        入参说明：
            name - 已 trim 且长度校验后的目标名称。
            exclude_id - 需要排除的当前人物 ID，避免匹配自身。
            conn - 可选事务连接。
        返回值说明：Optional[FacePersonDBModel] - ID 最小的同名有效人物；无匹配时返回 None。
        """
        people: type = DBConstants.FacePerson
        face: type = DBConstants.FaceEmbedding
        aggregate: str = FacePeopleProcessor._active_aggregate_sql(
            f'AND p.{people.COL_NAME} = ? AND p.{people.COL_ID} <> ?'
        )
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT p.* {aggregate} GROUP BY p.{people.COL_ID} "
            f"HAVING COUNT(DISTINCT fe.{face.COL_FILE_PATH}) > 0 "
            f"ORDER BY p.{people.COL_ID} ASC LIMIT 1",
            (FileType.IMAGE.value, name, exclude_id), is_query=True, fetch_one=True, conn=conn
        )
        return FacePersonDBModel(**row) if row else None

    @staticmethod
    def merge_people(source_id: int, target_id: int, name: str,
                     conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：把源人物的全部人脸归属与人物分类覆盖迁移到目标人物，更新目标名称后删除源人物。
        入参说明：
            source_id - 被合并的源人物 ID。
            target_id - 保留的同名目标人物 ID。
            name - 合并后目标人物使用的新名称（已 trim 且长度校验）。
            conn - 可选事务连接；传入时参与外层事务。
        返回值说明：bool - 源和目标均存在且迁移完成时返回 True，否则不做任何修改并返回 False。
        """
        people: type = DBConstants.FacePerson
        assignment: type = DBConstants.FacePersonAssignment
        override: type = DBConstants.PhotoCategoryOverride
        if source_id <= 0 or target_id <= 0 or source_id == target_id:
            return False
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            if FacePeopleProcessor.get_person(source_id, conn=tx) is None \
                    or FacePeopleProcessor.get_person(target_id, conn=tx) is None:
                return False
            BaseDBProcessor._execute(
                f"UPDATE {assignment.TABLE_NAME} SET {assignment.COL_PERSON_ID} = ? "
                f"WHERE {assignment.COL_PERSON_ID} = ?",
                (target_id, source_id), conn=tx
            )
            BaseDBProcessor._execute(
                f"UPDATE {override.TABLE_NAME} SET {override.COL_PERSON_ID} = ?, "
                f"{override.COL_UPDATED_AT} = CURRENT_TIMESTAMP "
                f"WHERE {override.COL_PERSON_ID} = ? AND {override.COL_CATEGORY} = ?",
                (target_id, source_id, override.CATEGORY_PERSON), conn=tx
            )
            BaseDBProcessor._execute(
                f"UPDATE {people.TABLE_NAME} SET {people.COL_NAME} = ?, "
                f"{people.COL_IS_CONFIRMED} = 1, {people.COL_UPDATED_AT} = CURRENT_TIMESTAMP "
                f"WHERE {people.COL_ID} = ?",
                (name, target_id), conn=tx
            )
            BaseDBProcessor._execute(
                f"DELETE FROM {people.TABLE_NAME} WHERE {people.COL_ID} = ?",
                (source_id,), conn=tx
            )
            # 迁移完成后按目标人物当前全部样本重算质心和样本数，确保后续自动聚类使用合并后的特征。
            FacePeopleProcessor.recalculate_people([target_id], conn=tx)
        return True

    @staticmethod
    def confirm_person(person_id: int, conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：将人物标记为已确认，通常由人工重命名或逐脸纠错触发。
        入参说明：person_id - 人物 ID；conn - 可选外部事务连接。
        返回值说明：bool - 人物存在并更新时返回 True。
        """
        people: type = DBConstants.FacePerson
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            affected: int = BaseDBProcessor._execute(
                f"UPDATE {people.TABLE_NAME} SET {people.COL_IS_CONFIRMED} = 1, "
                f"{people.COL_UPDATED_AT} = CURRENT_TIMESTAMP WHERE {people.COL_ID} = ?",
                (person_id,), conn=tx
            )
        return affected > 0

    @staticmethod
    def _active_aggregate_sql(where_sql: str = '') -> str:
        """
        用途说明：生成只统计路径与 MD5 匹配有效索引的人物聚合 SQL 片段。
        入参说明：where_sql - 附加人物筛选条件，仅由内部固定调用提供。
        返回值说明：str - 包含照片数、有效人脸数和头像人脸 ID 的 SQL。
        """
        people: type = DBConstants.FacePerson
        assignment: type = DBConstants.FacePersonAssignment
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        return f"""
            FROM {people.TABLE_NAME} p
            LEFT JOIN {assignment.TABLE_NAME} a ON a.{assignment.COL_PERSON_ID} = p.{people.COL_ID}
            LEFT JOIN {face.TABLE_NAME} fe ON fe.{face.COL_ID} = a.{assignment.COL_FACE_ID}
            LEFT JOIN {file_index.TABLE_NAME} f ON
              ((f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH}
                AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5})
               OR EXISTS (SELECT 1 FROM {DBConstants.PhotoCategoryOverride.TABLE_NAME} o
                  WHERE o.{DBConstants.PhotoCategoryOverride.COL_FILE_PATH} = f.{file_index.COL_FILE_PATH}
                    AND o.{DBConstants.PhotoCategoryOverride.COL_FILE_MD5} = f.{file_index.COL_FILE_MD5}
                    AND o.{DBConstants.PhotoCategoryOverride.COL_CATEGORY} = '{DBConstants.PhotoCategoryOverride.CATEGORY_PERSON}'
                    AND o.{DBConstants.PhotoCategoryOverride.COL_PERSON_ID} = p.{people.COL_ID}))
            WHERE f.{file_index.COL_FILE_TYPE} = ? AND {file_index.active_condition('f')} {where_sql}
              AND (fe.{face.COL_ID} IS NOT NULL OR EXISTS (
                  SELECT 1 FROM {DBConstants.PhotoCategoryOverride.TABLE_NAME} o2
                  WHERE o2.{DBConstants.PhotoCategoryOverride.COL_FILE_PATH} = f.{file_index.COL_FILE_PATH}
                    AND o2.{DBConstants.PhotoCategoryOverride.COL_FILE_MD5} = f.{file_index.COL_FILE_MD5}
                    AND o2.{DBConstants.PhotoCategoryOverride.COL_CATEGORY} = '{DBConstants.PhotoCategoryOverride.CATEGORY_PERSON}'
                    AND o2.{DBConstants.PhotoCategoryOverride.COL_PERSON_ID} = p.{people.COL_ID}))
              AND NOT EXISTS (SELECT 1 FROM {DBConstants.PhotoCategoryOverride.TABLE_NAME} o3
                  WHERE o3.{DBConstants.PhotoCategoryOverride.COL_FILE_PATH} = f.{file_index.COL_FILE_PATH}
                    AND o3.{DBConstants.PhotoCategoryOverride.COL_FILE_MD5} = f.{file_index.COL_FILE_MD5}
                    AND (o3.{DBConstants.PhotoCategoryOverride.COL_CATEGORY} != '{DBConstants.PhotoCategoryOverride.CATEGORY_PERSON}'
                         OR o3.{DBConstants.PhotoCategoryOverride.COL_PERSON_ID} != p.{people.COL_ID}))
        """

    @staticmethod
    def _fill_avatar_fields(items: List[FacePersonDBModel]) -> None:
        """
        用途说明：按头像人脸 ID 分批补齐路径、人脸框和原图尺寸，不改变传入列表顺序。
        入参说明：items - 已聚合出 avatar_face_id 的人物列表。
        返回值说明：无；字段直接写入人物模型。
        """
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        face_ids: List[int] = [int(item.avatar_face_id) for item in items if item.avatar_face_id is not None]
        details: dict[int, dict] = {}
        for start in range(0, len(face_ids), 500):
            batch: List[int] = face_ids[start:start + 500]
            placeholders: str = ','.join('?' for _ in batch)
            rows: List[dict] = BaseDBProcessor._execute(
                f"SELECT fe.{face.COL_ID} AS face_id, fe.{face.COL_FILE_PATH} AS file_path, "
                f"fe.{face.COL_BBOX_X} AS bbox_x, fe.{face.COL_BBOX_Y} AS bbox_y, "
                f"fe.{face.COL_BBOX_WIDTH} AS bbox_width, fe.{face.COL_BBOX_HEIGHT} AS bbox_height, "
                f"f.{file_index.COL_MEDIA_WIDTH} AS media_width, "
                f"f.{file_index.COL_MEDIA_HEIGHT} AS media_height "
                f"FROM {face.TABLE_NAME} fe INNER JOIN {file_index.TABLE_NAME} f "
                f"ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
                f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
                f"WHERE fe.{face.COL_ID} IN ({placeholders})",
                tuple(batch), is_query=True
            )
            details.update({int(row['face_id']): row for row in rows})
        for item in items:
            row: Optional[dict] = details.get(int(item.avatar_face_id or 0))
            if row is None:
                continue
            item.avatar_file_path = row['file_path']
            item.bbox_x = float(row['bbox_x'])
            item.bbox_y = float(row['bbox_y'])
            item.bbox_width = float(row['bbox_width'])
            item.bbox_height = float(row['bbox_height'])
            item.media_width = row['media_width']
            item.media_height = row['media_height']

    @staticmethod
    def count_active_people() -> int:
        """
        用途说明：统计至少关联一张有效照片的人物数量。
        入参说明：无。
        返回值说明：int - 可见人物总数。
        """
        people: type = DBConstants.FacePerson
        file_index: type = DBConstants.FileIndex
        aggregate: str = FacePeopleProcessor._active_aggregate_sql()
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT COUNT(*) AS total FROM (SELECT p.{people.COL_ID} {aggregate} "
            f"GROUP BY p.{people.COL_ID} HAVING COUNT(DISTINCT f.{file_index.COL_FILE_PATH}) > 0)",
            (FileType.IMAGE.value,), is_query=True, fetch_one=True
        )
        return int(row['total']) if row else 0

    @staticmethod
    def list_active_people(after_id: int = 0,
                           limit: int = 100) -> CursorPaginationResult[FacePersonDBModel]:
        """
        用途说明：按人物 ID 游标分页查询具有有效照片的人物及其去重统计。
        入参说明：after_id - 上一批人物 ID；limit - 单批数量，调用方限制为 1-500。
        返回值说明：CursorPaginationResult[FacePersonDBModel] - 人物列表和固定 ID 升序游标信息。
        """
        people: type = DBConstants.FacePerson
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        aggregate: str = FacePeopleProcessor._active_aggregate_sql('AND p.id > ?')
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT p.*, COUNT(DISTINCT f.{file_index.COL_FILE_PATH}) AS photo_count, "
            f"COUNT(fe.{face.COL_ID}) AS face_count, MIN(fe.{face.COL_ID}) AS avatar_face_id "
            f"{aggregate} GROUP BY p.{people.COL_ID} "
            f"HAVING COUNT(DISTINCT fe.{face.COL_FILE_PATH}) > 0 "
            f"ORDER BY p.{people.COL_ID} ASC LIMIT ?",
            (FileType.IMAGE.value, after_id, limit), is_query=True
        )
        items: List[FacePersonDBModel] = [FacePersonDBModel(**row) for row in rows]
        FacePeopleProcessor._fill_avatar_fields(items)
        return CursorPaginationResult(
            total=FacePeopleProcessor.count_active_people(), list=items, limit=limit,
            sort_by='id', order='ASC'
        )

    @staticmethod
    def get_active_person(person_id: int) -> Optional[FacePersonDBModel]:
        """
        用途说明：读取单个人物，仅在至少有一张有效照片时返回。
        入参说明：person_id - 人物 ID。
        返回值说明：Optional[FacePersonDBModel] - 带头像和有效统计的人物，否则返回 None。
        """
        people: type = DBConstants.FacePerson
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        aggregate: str = FacePeopleProcessor._active_aggregate_sql('AND p.id = ?')
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT p.*, COUNT(DISTINCT f.{file_index.COL_FILE_PATH}) AS photo_count, "
            f"COUNT(fe.{face.COL_ID}) AS face_count, MIN(fe.{face.COL_ID}) AS avatar_face_id "
            f"{aggregate} GROUP BY p.{people.COL_ID} "
            f"HAVING COUNT(DISTINCT f.{file_index.COL_FILE_PATH}) > 0",
            (FileType.IMAGE.value, person_id), is_query=True, fetch_one=True
        )
        if row is None:
            return None
        item: FacePersonDBModel = FacePersonDBModel(**row)
        FacePeopleProcessor._fill_avatar_fields([item])
        return item

    @staticmethod
    def get_file_faces(file_path: str) -> List[dict]:
        """
        用途说明：查询路径与 MD5 匹配有效索引的图片人脸及人物名称，按人脸序号返回。
        入参说明：file_path - 图片完整路径。
        返回值说明：List[dict] - 包含人脸框、置信度和可选人物映射的数据库行。
        """
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        assignment: type = DBConstants.FacePersonAssignment
        people: type = DBConstants.FacePerson
        return BaseDBProcessor._execute(
            f"SELECT fe.{face.COL_ID} AS id, fe.{face.COL_FACE_INDEX} AS face_index, "
            f"a.{assignment.COL_PERSON_ID} AS person_id, p.{people.COL_NAME} AS person_name, "
            f"fe.{face.COL_BBOX_X} AS bbox_x, fe.{face.COL_BBOX_Y} AS bbox_y, "
            f"fe.{face.COL_BBOX_WIDTH} AS bbox_width, fe.{face.COL_BBOX_HEIGHT} AS bbox_height, "
            f"fe.{face.COL_CONFIDENCE} AS confidence "
            f"FROM {file_index.TABLE_NAME} f INNER JOIN {face.TABLE_NAME} fe "
            f"ON fe.{face.COL_FILE_PATH} = f.{file_index.COL_FILE_PATH} "
            f"AND fe.{face.COL_FILE_MD5} = f.{file_index.COL_FILE_MD5} "
            f"LEFT JOIN {assignment.TABLE_NAME} a ON a.{assignment.COL_FACE_ID} = fe.{face.COL_ID} "
            f"LEFT JOIN {people.TABLE_NAME} p ON p.{people.COL_ID} = a.{assignment.COL_PERSON_ID} "
            f"WHERE f.{file_index.COL_FILE_PATH} = ? AND f.{file_index.COL_FILE_TYPE} = ? "
            f"AND {file_index.active_condition('f')} "
            f"ORDER BY fe.{face.COL_FACE_INDEX} ASC, fe.{face.COL_ID} ASC",
            (file_path, FileType.IMAGE.value), is_query=True
        )

    @staticmethod
    def get_active_face(face_id: int,
                        conn: Optional[sqlite3.Connection] = None) -> Optional[FaceEmbeddingDBModel]:
        """
        用途说明：读取路径与 MD5 匹配有效索引的人脸，用于纠错和头像安全校验。
        入参说明：face_id - 人脸 ID；conn - 可选事务连接。
        返回值说明：Optional[FaceEmbeddingDBModel] - 有效人脸模型，否则返回 None。
        """
        face: type = DBConstants.FaceEmbedding
        file_index: type = DBConstants.FileIndex
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT fe.* FROM {face.TABLE_NAME} fe INNER JOIN {file_index.TABLE_NAME} f "
            f"ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
            f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
            f"WHERE fe.{face.COL_ID} = ? AND f.{file_index.COL_FILE_TYPE} = ? "
            f"AND {file_index.active_condition('f')}",
            (face_id, FileType.IMAGE.value), is_query=True, fetch_one=True, conn=conn
        )
        return FaceEmbeddingDBModel(**row) if row else None

    @staticmethod
    def _iter_person_embeddings(person_id: int,
                                conn: sqlite3.Connection) -> Iterable[bytes]:
        """
        用途说明：按人脸 ID 分页迭代单个人物当前索引内容的人脸特征，避免一次加载全部样本。
        入参说明：person_id - 人物 ID；conn - 事务连接。
        返回值说明：Iterable[bytes] - 归一化前的人脸特征 BLOB 迭代器。
        """
        face: type = DBConstants.FaceEmbedding
        assignment: type = DBConstants.FacePersonAssignment
        file_index: type = DBConstants.FileIndex
        after_id: int = 0
        while True:
            rows: List[dict] = BaseDBProcessor._execute(
                f"SELECT fe.{face.COL_ID}, fe.{face.COL_EMBEDDING} FROM {face.TABLE_NAME} fe "
                f"INNER JOIN {assignment.TABLE_NAME} a ON a.{assignment.COL_FACE_ID} = fe.{face.COL_ID} "
                f"INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = fe.{face.COL_FILE_PATH} "
                f"AND f.{file_index.COL_FILE_MD5} = fe.{face.COL_FILE_MD5} "
                f"WHERE a.{assignment.COL_PERSON_ID} = ? AND fe.{face.COL_ID} > ? "
                f"ORDER BY fe.{face.COL_ID} ASC LIMIT ?",
                (person_id, after_id, FacePeopleProcessor.BATCH_SIZE),
                is_query=True, conn=conn
            )
            if not rows:
                break
            for row in rows:
                yield bytes(row[face.COL_EMBEDDING])
            after_id = int(rows[-1][face.COL_ID])

    @staticmethod
    def recalculate_people(person_ids: Iterable[int],
                           conn: Optional[sqlite3.Connection] = None) -> None:
        """
        用途说明：重算指定人物的归一化质心和当前内容样本数，包含回收站中保留的人脸。
        入参说明：person_ids - 待重算人物 ID 集合；conn - 可选事务连接。
        返回值说明：无；人物不存在时跳过，零样本时质心置空且样本数归零。
        """
        people: type = DBConstants.FacePerson
        unique_ids: set[int] = {int(person_id) for person_id in person_ids if person_id}
        if not unique_ids:
            return
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            for person_id in sorted(unique_ids):
                centroid: bytes
                sample_count: int
                centroid, sample_count = FaceEmbeddingUtils.mean_centroid(
                    FacePeopleProcessor._iter_person_embeddings(person_id, tx)
                )
                BaseDBProcessor._execute(
                    f"UPDATE {people.TABLE_NAME} SET {people.COL_CENTROID} = ?, "
                    f"{people.COL_SAMPLE_COUNT} = ?, {people.COL_UPDATED_AT} = CURRENT_TIMESTAMP "
                    f"WHERE {people.COL_ID} = ?",
                    (centroid if centroid else None, sample_count, person_id), conn=tx
                )

    @staticmethod
    def delete_assignments_by_paths(file_paths: List[str],
                                    conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：永久删除人脸前清理其人物映射，并同步重算受影响人物质心和样本数。
        入参说明：file_paths - 待删除图片路径；conn - 可选事务连接。
        返回值说明：int - 删除的人脸映射数量。
        """
        if not file_paths:
            return 0
        face: type = DBConstants.FaceEmbedding
        assignment: type = DBConstants.FacePersonAssignment
        affected_people: set[int] = set()
        deleted: int = 0
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            for start in range(0, len(file_paths), 500):
                batch: List[str] = file_paths[start:start + 500]
                placeholders: str = ','.join('?' for _ in batch)
                rows: List[dict] = BaseDBProcessor._execute(
                    f"SELECT DISTINCT a.{assignment.COL_PERSON_ID} AS person_id "
                    f"FROM {assignment.TABLE_NAME} a INNER JOIN {face.TABLE_NAME} fe "
                    f"ON fe.{face.COL_ID} = a.{assignment.COL_FACE_ID} "
                    f"WHERE fe.{face.COL_FILE_PATH} IN ({placeholders})",
                    tuple(batch), is_query=True, conn=tx
                )
                affected_people.update(int(row['person_id']) for row in rows)
                deleted += BaseDBProcessor._execute(
                    f"DELETE FROM {assignment.TABLE_NAME} WHERE {assignment.COL_FACE_ID} IN "
                    f"(SELECT {face.COL_ID} FROM {face.TABLE_NAME} "
                    f"WHERE {face.COL_FILE_PATH} IN ({placeholders}))",
                    tuple(batch), conn=tx
                )
                # 每批路径处理后立即重算，避免大规模永久删除时累计全部人物 ID。
                FacePeopleProcessor.recalculate_people(affected_people, conn=tx)
                affected_people.clear()
        return deleted

    @staticmethod
    def cleanup_orphan_assignments(conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：清理已不存在人脸的归属映射，并重算受影响人物。
        入参说明：conn - 可选事务连接。
        返回值说明：int - 清理的孤立映射数量。
        """
        assignment: type = DBConstants.FacePersonAssignment
        face: type = DBConstants.FaceEmbedding
        deleted: int = 0
        after_id: int = 0
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            while True:
                rows: List[dict] = BaseDBProcessor._execute(
                    f"SELECT a.{assignment.COL_FACE_ID} AS face_id, "
                    f"a.{assignment.COL_PERSON_ID} AS person_id FROM {assignment.TABLE_NAME} a "
                    f"WHERE a.{assignment.COL_FACE_ID} > ? AND NOT EXISTS ("
                    f"SELECT 1 FROM {face.TABLE_NAME} fe WHERE fe.{face.COL_ID} = a.{assignment.COL_FACE_ID}) "
                    f"ORDER BY a.{assignment.COL_FACE_ID} ASC LIMIT ?",
                    (after_id, FacePeopleProcessor.BATCH_SIZE), is_query=True, conn=tx
                )
                if not rows:
                    break
                face_ids: List[int] = [int(row['face_id']) for row in rows]
                affected_people: set[int] = {int(row['person_id']) for row in rows}
                placeholders: str = ','.join('?' for _ in face_ids)
                deleted += BaseDBProcessor._execute(
                    f"DELETE FROM {assignment.TABLE_NAME} WHERE {assignment.COL_FACE_ID} IN ({placeholders})",
                    tuple(face_ids), conn=tx
                )
                FacePeopleProcessor.recalculate_people(affected_people, conn=tx)
                after_id = face_ids[-1]
                if len(rows) < FacePeopleProcessor.BATCH_SIZE:
                    break
        return deleted

    @staticmethod
    def clear_all(conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：清空人脸归属和人物表，并重置人物自增序列，可参与外层事务。
        入参说明：conn - 可选事务连接。
        返回值说明：bool - 是否清空成功。
        """
        assignment: type = DBConstants.FacePersonAssignment
        people: type = DBConstants.FacePerson
        with (db_manager.transaction() if conn is None else nullcontext(conn)) as tx:
            BaseDBProcessor._execute(f"DELETE FROM {assignment.TABLE_NAME}", conn=tx)
            BaseDBProcessor._execute(f"DELETE FROM {people.TABLE_NAME}", conn=tx)
            BaseDBProcessor._execute(
                "DELETE FROM sqlite_sequence WHERE name = ?", (people.TABLE_NAME,), conn=tx
            )
        return True
