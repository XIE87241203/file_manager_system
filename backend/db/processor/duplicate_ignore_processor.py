import sqlite3
from typing import List, Optional, Set

from backend.db.db_constants import DBConstants
from backend.db.processor.base_db_processor import BaseDBProcessor


class DuplicateIgnoreProcessor(BaseDBProcessor):
    """
    用途说明：查重忽略清单数据库处理器，负责 duplicate_ignore_list 表的相关操作。
    忽略清单持久保存被用户忽略的文件路径，使这些文件在后续查重中不再显示为重复。
    """

    @staticmethod
    def add_ignored(file_paths: List[str], conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：批量添加被忽略的文件路径（已存在则忽略，不重复插入）。
        入参说明：
            file_paths (List[str]): 待忽略的文件完整路径列表。
            conn (Optional[sqlite3.Connection]): 数据库连接对象（可选，支持外部事务）。
        返回值说明：int - 实际新增的记录条数。
        """
        if not file_paths:
            return 0

        table = DBConstants.DuplicateIgnoreList
        query: str = f'''
            INSERT OR IGNORE INTO {table.TABLE_NAME} ({table.COL_FILE_PATH})
            VALUES (?)
        '''
        # 分批执行，规避 SQLite 单次绑定变量上限
        total: int = 0
        chunk_size: int = 500
        for start in range(0, len(file_paths), chunk_size):
            chunk = file_paths[start:start + chunk_size]
            data = [(path,) for path in chunk]
            total += BaseDBProcessor._execute_batch(query, data, conn=conn)
        return total

    @staticmethod
    def get_ignored_path_set(conn: Optional[sqlite3.Connection] = None) -> Set[str]:
        """
        用途说明：获取全部被忽略的文件路径集合，供计算层快速判定。
        入参说明：conn (Optional[sqlite3.Connection]): 数据库连接对象（可选）。
        返回值说明：Set[str] - 被忽略的文件路径集合。
        """
        table = DBConstants.DuplicateIgnoreList
        query: str = f"SELECT {table.COL_FILE_PATH} FROM {table.TABLE_NAME}"
        rows = BaseDBProcessor._execute(query, is_query=True, conn=conn)
        return {row[table.COL_FILE_PATH] for row in rows}

    @staticmethod
    def clear_all(conn: Optional[sqlite3.Connection] = None) -> bool:
        """
        用途说明：清空整个查重忽略清单。
        入参说明：conn (Optional[sqlite3.Connection]): 数据库连接对象（可选）。
        返回值说明：bool - 是否成功。
        """
        BaseDBProcessor._execute(
            f"DELETE FROM {DBConstants.DuplicateIgnoreList.TABLE_NAME}",
            conn=conn
        )
        return True

    @staticmethod
    def count(conn: Optional[sqlite3.Connection] = None) -> int:
        """
        用途说明：统计忽略清单中的记录数。
        入参说明：conn (Optional[sqlite3.Connection]): 数据库连接对象（可选）。
        返回值说明：int - 忽略记录数。
        """
        table = DBConstants.DuplicateIgnoreList
        query: str = f"SELECT COUNT(*) AS total FROM {table.TABLE_NAME}"
        row = BaseDBProcessor._execute(query, is_query=True, fetch_one=True, conn=conn)
        return int(row['total']) if row else 0
