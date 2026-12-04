import os
import contextvars
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

from backend.common.global_error_handler import GlobalErrorCapture
from backend.common.repo_context import get_current_repo_id

class ThreadPoolManager:
    """
    用途：后端全局共享的线程池管理类，采用单例模式实现。
    提供统一的后台任务执行入口，避免重复创建线程池。
    """
    
    _instance = None
    _executor: ThreadPoolExecutor = None

    def __new__(cls) -> 'ThreadPoolManager':
        """
        用途：实现单例模式，确保整个应用只存在一个线程池管理器。
        入参说明：无
        返回值说明：ThreadPoolManager - 单例实例
        """
        if cls._instance is None:
            cls._instance = super(ThreadPoolManager, cls).__new__(cls)
            # 根据 CPU 核心数动态调整线程池大小，IO 密集型任务推荐 核心数 * 2 到 * 5
            # 此处取 16 和 核心数*4 的最小值，确保不会过度占用资源
            max_workers = min(16, (os.cpu_count() or 4) * 4)
            cls._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="GlobalPool")
        return cls._instance

    @staticmethod
    def submit(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """
        用途：向全局线程池提交一个异步任务。
        入参说明：
            fn (Callable): 要执行的函数。
            *args: 函数的位置参数。
            **kwargs: 函数的关键字参数。
        返回值说明：Future - 返回一个 Future 对象，用于获取任务执行结果或状态。
        """
        manager = ThreadPoolManager()
        # 复制当前上下文（含仓库 ID），使后台任务继承提交者的仓库上下文
        ctx = contextvars.copy_context()
        module_name: str = str(getattr(fn, '__module__', '') or '')
        callable_name: str = str(
            getattr(fn, '__qualname__', '') or getattr(fn, '__name__', '') or 'task'
        )
        task_name: str = f'{module_name}.{callable_name}'
        repo_id: Optional[int] = get_current_repo_id()

        def guarded_callable() -> Any:
            """
            用途说明：包住实际后台任务，捕获未处理异常并写入统一日志后原样抛出。
            入参说明：无；使用提交时捕获的函数、参数、任务名和仓库 ID。
            返回值说明：Any - 原任务返回值；异常时保持原异常向上抛出。
            """
            try:
                return fn(*args, **kwargs)
            except BaseException as error:
                GlobalErrorCapture.capture_async_task_exception(error, task_name, repo_id)
                raise

        return manager._executor.submit(ctx.run, guarded_callable)

    @staticmethod
    def shutdown(wait: bool = True) -> None:
        """
        用途：关闭全局线程池。通常在后端应用停止时调用。
        入参说明：
            wait (bool): 是否等待所有任务完成后再关闭。
        返回值说明：无
        """
        if ThreadPoolManager._executor:
            ThreadPoolManager._executor.shutdown(wait=wait)
