import sqlite3
from contextlib import nullcontext
from typing import List, Optional, Set

from backend.db.db_constants import DBConstants
from backend.db.db_manager import db_manager
from backend.db.processor.base_db_processor import BaseDBProcessor
from backend.model.file_move_info import FileMoveInfo


class AlbumFavoriteProcessor(BaseDBProcessor):
    """
    用途说明：相册用户收藏的数据库处理器，收藏按全局用户独立保存。
    """

    @staticmethod
    def get_favorite_paths(user_id: int, file_paths: List[str]) -> Set[str]:
        """
        用途说明：批量查询指定用户在给定媒体中已收藏的路径集合。
        入参说明：
            user_id (int) - 全局用户主键。
            file_paths (List[str]) - 媒体完整路径列表。
        返回值说明：Set[str] - 已收藏的媒体路径集合。
        """
        if not file_paths:
            return set()
        favorite: type = DBConstants.AlbumUserFavorite
        result: Set[str] = set()
        for start in range(0, len(file_paths), 500):
            batch: List[str] = file_paths[start:start + 500]
            placeholders: str = ','.join('?' for _ in batch)
            rows: List[dict] = BaseDBProcessor._execute(
                f"SELECT {favorite.COL_FILE_PATH} FROM {favorite.TABLE_NAME} "
                f"WHERE {favorite.COL_USER_ID} = ? "
                f"AND {favorite.COL_FILE_PATH} IN ({placeholders})",
                (user_id, *batch), is_query=True
            )
            result.update(str(row[favorite.COL_FILE_PATH]) for row in rows)
        return result

    @staticmethod
    def is_favorite(user_id: int, file_path: str) -> bool:
        """
        用途说明：判断指定用户是否已收藏某张媒体。
        入参说明：user_id (int) - 全局用户主键；file_path (str) - 媒体完整路径。
        返回值说明：bool - 已收藏返回 True。
        """
        favorite: type = DBConstants.AlbumUserFavorite
        row: Optional[dict] = BaseDBProcessor._execute(
            f"SELECT 1 AS found FROM {favorite.TABLE_NAME} "
            f"WHERE {favorite.COL_USER_ID} = ? AND {favorite.COL_FILE_PATH} = ?",
            (user_id, file_path), is_query=True, fetch_one=True
        )
        return bool(row)

    @staticmethod
    def add_favorite(user_id: int, file_path: str, file_md5: str) -> bool:
        """
        用途说明：为指定用户收藏媒体，重复收藏时只更新内容标识。
        入参说明：
            user_id (int) - 全局用户主键。
            file_path (str) - 媒体完整路径。
            file_md5 (str) - 当前媒体内容标识。
        返回值说明：bool - 写入成功返回 True。
        """
        favorite: type = DBConstants.AlbumUserFavorite
        affected: int = BaseDBProcessor._execute(
            f"INSERT INTO {favorite.TABLE_NAME} "
            f"({favorite.COL_USER_ID}, {favorite.COL_FILE_PATH}, {favorite.COL_FILE_MD5}, "
            f"{favorite.COL_CREATED_AT}) VALUES (?, ?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(user_id, file_path) DO UPDATE SET file_md5 = excluded.file_md5",
            (user_id, file_path, file_md5)
        )
        return affected >= 0

    @staticmethod
    def remove_favorite(user_id: int, file_path: str) -> bool:
        """
        用途说明：取消指定用户对某张媒体的收藏。
        入参说明：user_id (int) - 全局用户主键；file_path (str) - 媒体完整路径。
        返回值说明：bool - 成功执行删除返回 True。
        """
        favorite: type = DBConstants.AlbumUserFavorite
        BaseDBProcessor._execute(
            f"DELETE FROM {favorite.TABLE_NAME} "
            f"WHERE {favorite.COL_USER_ID} = ? AND {favorite.COL_FILE_PATH} = ?",
            (user_id, file_path)
        )
        return True

    @staticmethod
    def delete_by_paths(file_paths: List[str],
                        conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：永久删除文件时清理全部用户对该文件的收藏记录。
        入参说明：
            file_paths (List[str]) - 已删除文件的完整路径列表。
            conn (Optional[sqlite3.Connection]) - 可选外部事务连接。
        返回值说明：int - 删除的收藏记录数。
        """
        if not file_paths:
            return 0
        favorite: type = DBConstants.AlbumUserFavorite
        affected: int = 0
        context: nullcontext = nullcontext(conn) if conn is not None else db_manager.transaction()
        with context as connection:
            for start in range(0, len(file_paths), 500):
                batch: List[str] = file_paths[start:start + 500]
                placeholders: str = ','.join('?' for _ in batch)
                affected += BaseDBProcessor._execute(
                    f"DELETE FROM {favorite.TABLE_NAME} "
                    f"WHERE {favorite.COL_FILE_PATH} IN ({placeholders})",
                    tuple(batch), conn=connection
                )
        return affected

    @staticmethod
    def update_paths(changes: List[FileMoveInfo],
                     conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：文件移动或改名时同步迁移所有用户的收藏路径，保持收藏关系不变。
        入参说明：
            changes (List[FileMoveInfo]) - 路径变更列表。
            conn (Optional[sqlite3.Connection]) - 可选外部事务连接。
        返回值说明：int - 更新或清理的收藏记录数。
        """
        favorite: type = DBConstants.AlbumUserFavorite
        affected: int = 0
        context: nullcontext = nullcontext(conn) if conn is not None else db_manager.transaction()
        with context as connection:
            for change in changes:
                if change.old_path == change.new_path:
                    continue
                BaseDBProcessor._execute(
                    f"DELETE FROM {favorite.TABLE_NAME} WHERE {favorite.COL_FILE_PATH} = ?",
                    (change.new_path,), conn=connection
                )
                affected += BaseDBProcessor._execute(
                    f"UPDATE {favorite.TABLE_NAME} SET {favorite.COL_FILE_PATH} = ? "
                    f"WHERE {favorite.COL_FILE_PATH} = ?",
                    (change.new_path, change.old_path), conn=connection
                )
        return affected
