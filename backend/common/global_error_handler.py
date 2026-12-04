import faulthandler
import os
import re
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from flask import g, has_request_context, request

from backend.common.i18n_utils import t
from backend.common.log_utils import LogUtils
from backend.common.repo_context import get_current_repo_id


@dataclass
class _ErrorSignatureState:
    """用途说明：记录同类异常的限流窗口与抑制次数。"""
    window_start: float = 0.0
    suppressed_count: int = 0


class GlobalErrorCapture:
    """
    用途说明：统一捕获 Flask 请求、主线程、后台线程、线程池任务、不可抛出异常和原生崩溃。
    说明：仅负责记录，不改变业务返回；原生崩溃无法被 Python 捕获，只能通过 faulthandler 留下调用栈。
    """

    MAX_STACK_LENGTH: int = 16000
    MAX_CLIENT_STACK_LENGTH: int = 8000
    MAX_CLIENT_MESSAGE_LENGTH: int = 1000
    MAX_CLIENT_PAGE_LENGTH: int = 300
    MAX_CLIENT_SOURCE_LENGTH: int = 500
    MAX_CLIENT_BODY_BYTES: int = 16384
    DEDUP_WINDOW_SECONDS: float = 60.0
    MAX_SIGNATURE_STATES: int = 512
    CLIENT_REPORT_WINDOW_SECONDS: float = 60.0
    CLIENT_REPORT_MAX_PER_WINDOW: int = 10
    MAX_CLIENT_IDENTITIES: int = 512
    NATIVE_CRASH_LOG_FILENAME: str = 'native_crash.log'
    NATIVE_CRASH_LOG_MAX_BYTES: int = 5 * 1024 * 1024

    _installed: bool = False
    _install_lock: threading.RLock = threading.RLock()
    _state_lock: threading.Lock = threading.Lock()
    _thread_local: threading.local = threading.local()
    _signature_states: Dict[str, _ErrorSignatureState] = {}
    _client_report_times: Dict[str, List[float]] = {}
    _native_file: Optional[Any] = None
    _original_excepthook: Any = None
    _original_threading_excepthook: Any = None
    _original_unraisablehook: Any = None

    _SENSITIVE_PATTERN: re.Pattern[str] = re.compile(
        r'(?i)\b(token|password|passwd|authorization|old_password|new_password)\b\s*[:=]\s*["\']?([^\s,;}"\']+)'
    )
    _CONTROL_CHAR_PATTERN: re.Pattern[str] = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')

    @classmethod
    def install(cls) -> None:
        """
        用途说明：安装进程级、线程级和原生崩溃捕获钩子；重复调用不会重复安装。
        入参说明：无。
        返回值说明：无。
        """
        with cls._install_lock:
            if cls._installed:
                return
            cls._original_excepthook = sys.excepthook
            cls._original_threading_excepthook = getattr(threading, 'excepthook', None)
            cls._original_unraisablehook = getattr(sys, 'unraisablehook', None)

            sys.excepthook = cls._handle_process_exception
            if hasattr(threading, 'excepthook'):
                threading.excepthook = cls._handle_thread_exception
            if hasattr(sys, 'unraisablehook'):
                sys.unraisablehook = cls._handle_unraisable_exception

            cls._install_native_capture()
            cls._installed = True
            LogUtils.info(t('sys_global_error_capture_enabled'))

    @classmethod
    def prepare_request(cls) -> None:
        """
        用途说明：为当前请求生成短请求 ID，供请求日志和异常日志关联。
        入参说明：无。
        返回值说明：无。
        """
        if not has_request_context():
            return
        if not getattr(g, 'request_id', None):
            g.request_id = uuid.uuid4().hex[:12]

    @classmethod
    def capture_request_exception(cls, error: BaseException) -> None:
        """
        用途说明：记录 Flask 请求处理链中的未捕获异常。
        入参说明：error (BaseException) - 未被业务捕获的异常对象。
        返回值说明：无。
        """
        if not has_request_context():
            cls.capture_exception('request', error, 'sys_process_unhandled_exception')
            return
        username: str = str(getattr(request, 'username', '') or '')
        request_id: str = str(getattr(g, 'request_id', '') or '')
        repo_id: str = str(get_current_repo_id())
        cls.capture_exception(
            'request',
            error,
            'sys_request_unhandled_exception',
            method=request.method,
            path=request.path,
            repo_id=repo_id,
            username=username,
            ip=str(request.remote_addr or ''),
            request_id=request_id
        )

    @classmethod
    def capture_async_task_exception(cls, error: BaseException, task_name: str,
                                     repo_id: Optional[int]) -> None:
        """
        用途说明：记录线程池后台任务中的未捕获异常。
        入参说明：
            error (BaseException) - 任务抛出的异常对象。
            task_name (str) - 提交任务的函数全名。
            repo_id (Optional[int]) - 任务提交时所属仓库 ID。
        返回值说明：无。
        """
        cls.capture_exception(
            f'async:{task_name}',
            error,
            'sys_async_task_unhandled_exception',
            task_name=task_name,
            repo_id=str(repo_id) if repo_id is not None else ''
        )

    @classmethod
    def capture_client_error(cls, username: str, page: str, source: str,
                             message: str, stack: str) -> None:
        """
        用途说明：记录前端上报的 JavaScript 异常或未处理 Promise 拒绝。
        入参说明：
            username (str) - 已登录用户名。
            page (str) - 发生异常的页面路径。
            source (str) - 异常来源文件、行号和列号。
            message (str) - 前端异常摘要。
            stack (str) - 前端堆栈文本。
        返回值说明：无。
        """
        safe_message: str = cls._sanitize_text(
            message, cls.MAX_CLIENT_MESSAGE_LENGTH, keep_newlines=False
        )
        safe_stack: str = cls._sanitize_text(
            stack, cls.MAX_CLIENT_STACK_LENGTH, keep_newlines=True
        )
        error: BaseException = RuntimeError(safe_message)
        cls.capture_exception(
            f'client:{page}',
            error,
            'sys_client_error',
            stack_override=safe_stack,
            username=cls._sanitize_text(username, 120, keep_newlines=False),
            page=cls._sanitize_text(page, cls.MAX_CLIENT_PAGE_LENGTH, keep_newlines=False),
            origin=cls._sanitize_text(source, cls.MAX_CLIENT_SOURCE_LENGTH, keep_newlines=False),
            message=safe_message
        )

    @classmethod
    def allow_client_report(cls, identity: str) -> bool:
        """
        用途说明：限制单个用户每分钟的前端异常上报次数，避免异常刷屏。
        入参说明：identity (str) - 用户标识，通常为用户名。
        返回值说明：bool - 允许上报返回 True，超过限制返回 False。
        """
        now: float = time.monotonic()
        with cls._state_lock:
            if len(cls._client_report_times) > cls.MAX_CLIENT_IDENTITIES:
                cls._client_report_times.clear()
            times: List[float] = cls._client_report_times.setdefault(identity, [])
            valid_times: List[float] = [
                item for item in times if now - item < cls.CLIENT_REPORT_WINDOW_SECONDS
            ]
            if len(valid_times) >= cls.CLIENT_REPORT_MAX_PER_WINDOW:
                cls._client_report_times[identity] = valid_times
                return False
            valid_times.append(now)
            cls._client_report_times[identity] = valid_times
            return True

    @classmethod
    def capture_exception(cls, source: str, error: BaseException, message_key: str,
                          stack_override: Optional[str] = None, **context: Any) -> None:
        """
        用途说明：统一格式化异常、抑制重复日志并写入 LogUtils。
        入参说明：
            source (str) - 异常来源，例如 request、thread、async 或 client。
            error (BaseException) - 异常对象。
            message_key (str) - 日志多语言 Key。
            stack_override (Optional[str]) - 前端等外部堆栈；为空时从异常对象生成。
            **context (Any) - 日志文案占位符参数。
        返回值说明：无。
        """
        if getattr(cls._thread_local, 'handling', False):
            cls._fallback_to_stderr(source, error, stack_override)
            return

        cls._thread_local.handling = True
        try:
            key: str = cls._build_signature_key(source, error)
            should_log: bool
            suppressed_count: int
            should_log, suppressed_count = cls._should_log(key)
            if not should_log:
                return

            raw_stack: str = stack_override if stack_override is not None else cls._format_exception(error)
            stack: str = cls._sanitize_text(
                raw_stack, cls.MAX_STACK_LENGTH, keep_newlines=True
            )
            message: str = t(message_key, stack=stack, **context)
            if suppressed_count > 0:
                repeat_message: str = t(
                    'sys_error_repeat_summary',
                    seconds=int(cls.DEDUP_WINDOW_SECONDS),
                    count=suppressed_count
                )
                message = f'{message}\n{repeat_message}'
            LogUtils.error(message)
        except Exception as logging_error:
            cls._fallback_to_stderr(source, error, f'{stack_override or ""}\n{logging_error}')
        finally:
            cls._thread_local.handling = False

    @classmethod
    def _handle_process_exception(cls, exc_type: Any, exc_value: Optional[BaseException],
                                  exc_traceback: Any) -> None:
        """
        用途说明：sys.excepthook 钩子，记录主线程未捕获异常后调用原始钩子。
        入参说明：exc_type、exc_value、exc_traceback - Python 标准异常上下文。
        返回值说明：无。
        """
        error: BaseException = exc_value if exc_value is not None else RuntimeError(str(exc_type))
        cls.capture_exception('process', error, 'sys_process_unhandled_exception')
        original = cls._original_excepthook
        if callable(original):
            try:
                original(exc_type, exc_value, exc_traceback)
            except Exception as hook_error:
                cls._fallback_to_stderr('process-hook', hook_error, '')

    @classmethod
    def _handle_thread_exception(cls, args: Any) -> None:
        """
        用途说明：threading.excepthook 钩子，记录普通线程未捕获异常后调用原始钩子。
        入参说明：args (Any) - threading.ExceptHookArgs 异常上下文。
        返回值说明：无。
        """
        error: BaseException = args.exc_value if args.exc_value is not None else RuntimeError('')
        thread: Any = getattr(args, 'thread', None)
        thread_name: str = str(getattr(thread, 'name', '') or '')
        thread_id: str = str(getattr(thread, 'ident', '') or '')
        target: Any = getattr(thread, '_target', None)
        target_name: str = str(
            getattr(target, '__qualname__', '') or getattr(target, '__name__', '') or ''
        )
        cls.capture_exception(
            f'thread:{thread_name}',
            error,
            'sys_thread_unhandled_exception',
            thread_name=thread_name,
            thread_id=thread_id,
            target_name=target_name
        )
        original = cls._original_threading_excepthook
        if callable(original):
            try:
                original(args)
            except Exception as hook_error:
                cls._fallback_to_stderr('thread-hook', hook_error, '')

    @classmethod
    def _handle_unraisable_exception(cls, args: Any) -> None:
        """
        用途说明：sys.unraisablehook 钩子，记录析构函数或 C 扩展回调中的不可抛出异常。
        入参说明：args (Any) - sys.UnraisableHookArgs 异常上下文。
        返回值说明：无。
        """
        error: BaseException = args.exc_value if args.exc_value is not None \
            else RuntimeError(str(getattr(args, 'err_msg', '') or ''))
        object_name: str = repr(getattr(args, 'object', None))
        error_message: str = str(getattr(args, 'err_msg', '') or '')
        cls.capture_exception(
            'unraisable',
            error,
            'sys_unraisable_exception',
            object_name=cls._sanitize_text(object_name, 200, keep_newlines=False),
            error_message=cls._sanitize_text(error_message, 500, keep_newlines=False)
        )
        original = cls._original_unraisablehook
        if callable(original):
            try:
                original(args)
            except Exception as hook_error:
                cls._fallback_to_stderr('unraisable-hook', hook_error, '')

    @classmethod
    def _install_native_capture(cls) -> None:
        """
        用途说明：启用 faulthandler，把原生崩溃时的 Python 调用栈写入独立日志文件。
        入参说明：无。
        返回值说明：无。
        """
        try:
            log_dir: str = os.path.join(os.getcwd(), 'data', 'log')
            os.makedirs(log_dir, exist_ok=True)
            crash_path: str = os.path.join(log_dir, cls.NATIVE_CRASH_LOG_FILENAME)
            if os.path.isfile(crash_path) and os.path.getsize(crash_path) > cls.NATIVE_CRASH_LOG_MAX_BYTES:
                rotated_path: str = f'{crash_path}.1'
                try:
                    os.replace(crash_path, rotated_path)
                except OSError:
                    pass
            cls._native_file = open(crash_path, 'a', encoding='utf-8', buffering=1)
            faulthandler.enable(file=cls._native_file, all_threads=True)
            LogUtils.info(t('sys_native_crash_log_enabled', path=crash_path))
        except Exception as error:
            cls._native_file = None
            LogUtils.error(t('sys_native_crash_log_failed', error=str(error)))

    @classmethod
    def _should_log(cls, key: str) -> Tuple[bool, int]:
        """
        用途说明：按异常特征做时间窗口限流，窗口结束后允许再次记录完整堆栈。
        入参说明：key (str) - 异常来源、类型和位置组成的特征键。
        返回值说明：Tuple[bool, int] - 是否记录，以及上次窗口被抑制的次数。
        """
        now: float = time.monotonic()
        with cls._state_lock:
            if len(cls._signature_states) > cls.MAX_SIGNATURE_STATES:
                cls._signature_states.clear()
            state: Optional[_ErrorSignatureState] = cls._signature_states.get(key)
            if state is None or now - state.window_start >= cls.DEDUP_WINDOW_SECONDS:
                suppressed_count: int = state.suppressed_count if state is not None else 0
                cls._signature_states[key] = _ErrorSignatureState(
                    window_start=now, suppressed_count=0
                )
                return True, suppressed_count
            state.suppressed_count += 1
            return False, state.suppressed_count

    @classmethod
    def _build_signature_key(cls, source: str, error: BaseException) -> str:
        """
        用途说明：生成异常去重键，包含来源、异常类型、最后栈帧位置和消息摘要。
        入参说明：
            source (str) - 异常来源。
            error (BaseException) - 异常对象。
        返回值说明：str - 稳定的去重键。
        """
        location: str = ''
        traceback_obj: Any = error.__traceback__
        while traceback_obj is not None:
            location = f'{traceback_obj.tb_frame.f_code.co_filename}:{traceback_obj.tb_lineno}'
            traceback_obj = traceback_obj.tb_next
        message: str = cls._sanitize_text(str(error), 120, keep_newlines=False)
        return f'{source}|{type(error).__name__}|{location}|{message}'

    @classmethod
    def _format_exception(cls, error: BaseException) -> str:
        """
        用途说明：把异常对象格式化为完整堆栈文本。
        入参说明：error (BaseException) - 异常对象。
        返回值说明：str - 堆栈文本。
        """
        return ''.join(traceback.format_exception(type(error), error, error.__traceback__))

    @classmethod
    def _sanitize_text(cls, value: Any, max_length: int, keep_newlines: bool) -> str:
        """
        用途说明：脱敏 Token、密码等敏感字段，移除控制字符并限制文本长度。
        入参说明：
            value (Any) - 原始文本或对象。
            max_length (int) - 最大字符数。
            keep_newlines (bool) - 是否保留换行用于堆栈。
        返回值说明：str - 处理后的安全文本。
        """
        text: str = str(value) if value is not None else ''
        text = cls._SENSITIVE_PATTERN.sub(lambda match: f'{match.group(1)}=***', text)
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        text = cls._CONTROL_CHAR_PATTERN.sub('', text)
        if not keep_newlines:
            text = text.replace('\n', ' ')
        if len(text) > max_length:
            text = text[:max_length] + t('sys_error_stack_truncated')
        return text

    @classmethod
    def _fallback_to_stderr(cls, source: str, error: BaseException,
                            stack_override: Optional[str]) -> None:
        """
        用途说明：日志系统自身异常时回退到标准错误，避免递归调用 LogUtils。
        入参说明：
            source (str) - 异常来源。
            error (BaseException) - 异常对象。
            stack_override (Optional[str]) - 已格式化的堆栈，可能为空。
        返回值说明：无。
        """
        try:
            stack: str = stack_override if stack_override else cls._format_exception(error)
            stream: Any = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
            if stream is not None:
                stream.write(f'[{source}] {type(error).__name__}: {error}\n{stack}\n')
                stream.flush()
        except Exception:
            # 最后的兜底路径也失败时不再抛出，避免影响原异常处理流程。
            return
