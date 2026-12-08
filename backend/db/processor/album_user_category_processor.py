import sqlite3
from contextlib import nullcontext
from typing import Dict, List, Optional, Tuple

from backend.common.file_type_enum import FileType
from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.db.db_constants import DBConstants
from backend.db.db_manager import db_manager
from backend.db.processor.base_db_processor import BaseDBProcessor
from backend.model.db.album_user_category_db_model import AlbumUserCategoryDBModel
from backend.model.db.file_index_db_model import FileIndexDBModel
from backend.model.file_move_info import FileMoveInfo


class AlbumUserCategoryProcessor(BaseDBProcessor):
    """
    用途说明：相册用户自定义分类与媒体分类归属的数据库处理器。
    """

    @staticmethod
    def list_categories() -> List[AlbumUserCategoryDBModel]:
        """
        用途说明：按名称不区分大小写升序读取当前仓库的全部用户分类。
        入参说明：无
        返回值说明：List[AlbumUserCategoryDBModel] - 分类列表，可能为空。
        """
        category: type = DBConstants.AlbumUserCategory
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {category.TABLE_NAME} ORDER BY {category.COL_NAME} COLLATE NOCASE ASC",
            is_query=True
        )
        return [AlbumUserCategoryDBModel(**row) for row in rows]

    @staticmethod
    def get_category(category_id: int) -> Optional[AlbumUserCategoryDBModel]:
        """
        用途说明：按主键读取单个用户分类。
        入参说明：category_id (int) - 分类主键。
        返回值说明：Optional[AlbumUserCategoryDBModel] - 分类记录，不存在时返回 None。
        """
        category: type = DBConstants.AlbumUserCategory
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {category.TABLE_NAME} WHERE {category.COL_ID} = ?",
            (category_id,), is_query=True, fetch_one=True
        )
        return AlbumUserCategoryDBModel(**row) if row else None

    @staticmethod
    def get_category_by_name(name: str) -> Optional[AlbumUserCategoryDBModel]:
        """
        用途说明：按名称（不区分大小写）读取用户分类，用于重名判断。
        入参说明：name (str) - 分类名称。
        返回值说明：Optional[AlbumUserCategoryDBModel] - 分类记录，不存在时返回 None。
        """
        category: type = DBConstants.AlbumUserCategory
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT * FROM {category.TABLE_NAME} "
            f"WHERE {category.COL_NAME} = ? COLLATE NOCASE",
            (name,), is_query=True, fetch_one=True
        )
        return AlbumUserCategoryDBModel(**row) if row else None

    @staticmethod
    def create_category(name: str) -> Optional[AlbumUserCategoryDBModel]:
        """
        用途说明：创建新的用户分类并返回创建的记录。
        入参说明：name (str) - 已校验并去空白的分类名称。
        返回值说明：Optional[AlbumUserCategoryDBModel] - 创建成功的分类；重名等写入失败时返回 None。
        """
        category: type = DBConstants.AlbumUserCategory
        try:
            BaseDBProcessor._execute(
                f"INSERT INTO {category.TABLE_NAME} ({category.COL_NAME}, "
                f"{category.COL_CREATED_AT}, {category.COL_UPDATED_AT}) "
                "VALUES (?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                (name,)
            )
        except sqlite3.IntegrityError as e:
            LogUtils.info(t('album_user_category_name_conflict_log', name=name, error=str(e)))
            return None
        return AlbumUserCategoryProcessor.get_category_by_name(name)

    @staticmethod
    def rename_category(category_id: int, name: str) -> bool:
        """
        用途说明：重命名用户分类，名称唯一约束冲突时视为失败。
        入参说明：category_id (int) - 分类主键；name (str) - 已校验并去空白的新名称。
        返回值说明：bool - 更新成功返回 True；不存在或重名返回 False。
        """
        category: type = DBConstants.AlbumUserCategory
        try:
            affected: int = BaseDBProcessor._execute(
                f"UPDATE {category.TABLE_NAME} SET {category.COL_NAME} = ?, "
                f"{category.COL_UPDATED_AT} = CURRENT_TIMESTAMP WHERE {category.COL_ID} = ?",
                (name, category_id)
            )
        except sqlite3.IntegrityError as e:
            LogUtils.info(t('album_user_category_name_conflict_log', name=name, error=str(e)))
            return False
        return affected > 0

    @staticmethod
    def delete_category(category_id: int) -> int:
        """
        用途说明：删除用户分类，并在同一事务内移除该分类下的全部媒体归属，不删除任何媒体文件。
        入参说明：category_id (int) - 分类主键。
        返回值说明：int - 被移除的分类归属记录数；分类不存在时返回 0。
        """
        category: type = DBConstants.AlbumUserCategory
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        removed_assignments: int = 0
        with db_manager.transaction() as conn:
            removed_assignments = BaseDBProcessor._execute(
                f"DELETE FROM {photo_category.TABLE_NAME} WHERE {photo_category.COL_CATEGORY_ID} = ?",
                (category_id,), conn=conn
            )
            BaseDBProcessor._execute(
                f"DELETE FROM {category.TABLE_NAME} WHERE {category.COL_ID} = ?",
                (category_id,), conn=conn
            )
        return removed_assignments

    @staticmethod
    def count_media_by_category() -> Dict[int, int]:
        """
        用途说明：统计每个用户分类下当前仓库有效图片或视频的数量。
        入参说明：无
        返回值说明：Dict[int, int] - 分类主键到有效媒体数量的映射，无媒体的分类不出现在结果中。
        """
        category: type = DBConstants.AlbumUserCategory
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        file_index: type = DBConstants.FileIndex
        rows: List[dict] = BaseDBProcessor._execute(
            f"SELECT pc.{photo_category.COL_CATEGORY_ID} AS category_id, COUNT(*) AS total "
            f"FROM {photo_category.TABLE_NAME} pc "
            f"INNER JOIN {file_index.TABLE_NAME} f ON f.{file_index.COL_FILE_PATH} = pc.{photo_category.COL_FILE_PATH} "
            f"WHERE f.{file_index.COL_FILE_TYPE} IN (?, ?) AND {file_index.active_condition('f')} "
            f"GROUP BY pc.{photo_category.COL_CATEGORY_ID}",
            (FileType.IMAGE.value, FileType.VIDEO.value), is_query=True
        )
        return {int(row['category_id']): int(row['total']) for row in rows}

    @staticmethod
    def get_category_id_map(file_paths: List[str]) -> Dict[str, int]:
        """
        用途说明：批量读取媒体当前归属的用户分类，供列表接口和分类弹窗回显。
        入参说明：file_paths (List[str]) - 媒体完整路径列表。
        返回值说明：Dict[str, int] - 媒体路径到分类主键的映射，无归属的路径不出现在结果中。
        """
        if not file_paths:
            return {}
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        result: Dict[str, int] = {}
        for start in range(0, len(file_paths), 500):
            batch: List[str] = file_paths[start:start + 500]
            placeholders: str = ','.join('?' for _ in batch)
            rows: List[dict] = BaseDBProcessor._execute(
                f"SELECT {photo_category.COL_FILE_PATH}, {photo_category.COL_CATEGORY_ID} "
                f"FROM {photo_category.TABLE_NAME} "
                f"WHERE {photo_category.COL_FILE_PATH} IN ({placeholders})",
                tuple(batch), is_query=True
            )
            for row in rows:
                result[str(row[photo_category.COL_FILE_PATH])] = int(row[photo_category.COL_CATEGORY_ID])
        return result

    @staticmethod
    def assign_category(file_paths: List[str], category_id: int) -> int:
        """
        用途说明：把有效图片或视频批量写入指定用户分类，同一文件只保留一个分类。
        入参说明：
            file_paths (List[str]) - 媒体完整路径列表。
            category_id (int) - 目标分类主键，调用方需先确认分类存在。
        返回值说明：int - 实际写入或更新的归属记录数。
        """
        if not file_paths:
            return 0
        file_index: type = DBConstants.FileIndex
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        affected: int = 0
        # 多批写入统一放在同一事务中，避免大批量选择时出现部分写入成功的结果
        with db_manager.transaction() as conn:
            for start in range(0, len(file_paths), 500):
                batch: List[str] = file_paths[start:start + 500]
                placeholders: str = ','.join('?' for _ in batch)
                rows: List[dict] = BaseDBProcessor._execute(
                    f"SELECT {file_index.COL_FILE_PATH}, {file_index.COL_FILE_MD5} "
                    f"FROM {file_index.TABLE_NAME} "
                    f"WHERE {file_index.COL_FILE_PATH} IN ({placeholders}) "
                    f"AND {file_index.COL_FILE_TYPE} IN (?, ?)",
                    tuple(batch) + (FileType.IMAGE.value, FileType.VIDEO.value),
                    is_query=True, conn=conn
                )
                if not rows:
                    continue
                data: List[Tuple[str, str, int]] = [
                    (str(row[file_index.COL_FILE_PATH]), str(row[file_index.COL_FILE_MD5] or ''), category_id)
                    for row in rows
                ]
                affected += BaseDBProcessor._execute_batch(
                    f"INSERT INTO {photo_category.TABLE_NAME} "
                    f"({photo_category.COL_FILE_PATH}, {photo_category.COL_FILE_MD5}, "
                    f"{photo_category.COL_CATEGORY_ID}, {photo_category.COL_UPDATED_AT}) "
                    "VALUES (?, ?, ?, CURRENT_TIMESTAMP) "
                    "ON CONFLICT(file_path) DO UPDATE SET file_md5 = excluded.file_md5, "
                    "category_id = excluded.category_id, updated_at = CURRENT_TIMESTAMP",
                    data, conn=conn
                )
        return affected

    @staticmethod
    def remove_category(file_paths: List[str]) -> int:
        """
        用途说明：把媒体批量移出用户分类，仅删除归属记录，不删除媒体文件。
        入参说明：file_paths (List[str]) - 媒体完整路径列表。
        返回值说明：int - 被移除的归属记录数。
        """
        return AlbumUserCategoryProcessor.delete_assignments_by_paths(file_paths)

    @staticmethod
    def delete_assignments_by_paths(file_paths: List[str],
                                    conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：按媒体路径批量删除用户分类归属，支持复用外部事务。
        入参说明：
            file_paths (List[str]) - 媒体完整路径列表。
            conn (Optional[sqlite3.Connection]) - 可选外部事务连接。
        返回值说明：int - 删除的归属记录数。
        """
        if not file_paths:
            return 0
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        affected: int = 0
        context: nullcontext = nullcontext(conn) if conn is not None else db_manager.transaction()
        with context as connection:
            for start in range(0, len(file_paths), 500):
                batch: List[str] = file_paths[start:start + 500]
                placeholders: str = ','.join('?' for _ in batch)
                affected += BaseDBProcessor._execute(
                    f"DELETE FROM {photo_category.TABLE_NAME} "
                    f"WHERE {photo_category.COL_FILE_PATH} IN ({placeholders})",
                    tuple(batch), conn=connection
                )
        return affected

    @staticmethod
    def update_paths(changes: List[FileMoveInfo],
                     conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：文件移动或改名时同步迁移用户分类归属路径。
        入参说明：
            changes (List[FileMoveInfo]) - 路径变更列表。
            conn (Optional[sqlite3.Connection]) - 可选外部事务连接。
        返回值说明：int - 更新或清理的归属记录数。
        """
        photo_category: type = DBConstants.AlbumUserPhotoCategory
        affected: int = 0
        context: nullcontext = nullcontext(conn) if conn is not None else db_manager.transaction()
        with context as connection:
            for change in changes:
                if change.old_path == change.new_path:
                    continue
                BaseDBProcessor._execute(
                    f"DELETE FROM {photo_category.TABLE_NAME} WHERE {photo_category.COL_FILE_PATH} = ?",
                    (change.new_path,), conn=connection
                )
                affected += BaseDBProcessor._execute(
                    f"UPDATE {photo_category.TABLE_NAME} SET {photo_category.COL_FILE_PATH} = ? "
                    f"WHERE {photo_category.COL_FILE_PATH} = ?",
                    (change.new_path, change.old_path), conn=connection
                )
        return affected
