"""
用途说明：视频缩略图子进程入口。
设计说明：
    1. OpenCV 的视频解码依赖原生 FFmpeg，个别损坏、特殊编码或挂载异常的视频可能在原生层
       崩溃，无法被 Python 的 try/except 捕获；放在独立子进程中执行可以避免整个服务被 139 带走。
    2. 子进程只负责解码一帧并写入 JPEG，不做数据库操作，也不导入业务模块，减少依赖和内存占用。
    3. 限制解码线程数和进程地址空间，避免单个视频异常占用过多内存；正常或异常退出都直接调用
       os._exit，跳过可能触发原生析构崩溃的解释器清理阶段。
    4. 不调用 VideoCapture.release；已确认部分视频会在 release 阶段触发 free(): invalid pointer，
       子进程完成写盘后直接退出，由操作系统回收原生资源。
"""
import faulthandler
import os
import sys
from typing import Any, List, Optional

import cv2

# 子进程允许使用的最大虚拟内存（2GB），超限时由系统拒绝分配，避免拖垮宿主机
MEMORY_LIMIT_BYTES: int = 2 * 1024 * 1024 * 1024
# 缩略图生成失败时的统一返回码
EXIT_CODE_FAILED: int = 1


class VideoThumbnailWorker:
    """
    用途说明：在独立子进程中为视频提取中间帧并生成缩略图。
    """

    # 保留 VideoCapture 与帧缓冲引用到进程退出：部分视频在 release/析构阶段会触发原生
    # free(): invalid pointer，子进程通过 os._exit 跳过析构，避免成功写入后再次崩溃
    _retained_handlers: List[cv2.VideoCapture] = []
    _retained_buffers: List[Any] = []

    @staticmethod
    def _limit_process_resources() -> None:
        """
        用途说明：限制子进程可用的地址空间并关闭核心转储，仅支持 POSIX 系统。
        入参说明：无。
        返回值说明：无；当前平台不支持 resource 模块时直接跳过。
        """
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        except (ImportError, OSError, ValueError):
            return

    @staticmethod
    def _write_error(message: str) -> None:
        """
        用途说明：把失败原因写入标准错误，由父进程统一记录到业务日志。
        入参说明：message (str) - 失败原因文本。
        返回值说明：无。
        """
        try:
            sys.stderr.write(message + '\n')
            sys.stderr.flush()
        except Exception:
            return

    @classmethod
    def extract(cls, video_path: str, output_path: str, size: int) -> int:
        """
        用途说明：打开视频、读取中间帧并缩放写入指定 JPEG 文件。
        入参说明：
            video_path (str) - 视频文件绝对路径。
            output_path (str) - 缩略图临时文件绝对路径，必须带 .jpg 后缀。
            size (int) - 缩略图最大边长。
        返回值说明：int - 成功返回 0，失败返回 1；原生崩溃时进程会被系统直接终止。
        """
        if size <= 0:
            cls._write_error('invalid size')
            return EXIT_CODE_FAILED
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except OSError as error:
                cls._write_error(f'remove old output failed: {error}')
                return EXIT_CODE_FAILED

        # 保留所有创建过的捕获对象，不显式 release：该调用在异常视频上可能触发原生崩溃，
        # 子进程写完缩略图后直接 os._exit，由操作系统统一回收资源
        handler: cv2.VideoCapture = cv2.VideoCapture(video_path, cv2.CAP_FFMPEG)
        cls._retained_handlers.append(handler)
        if not handler.isOpened():
            handler = cv2.VideoCapture(video_path)
            cls._retained_handlers.append(handler)
        try:
            if not handler.isOpened():
                cls._write_error('video open failed')
                return EXIT_CODE_FAILED

            frame_count: int = int(handler.get(cv2.CAP_PROP_FRAME_COUNT))
            middle_frame_index: int = max(0, frame_count // 2)
            handler.set(cv2.CAP_PROP_POS_FRAMES, middle_frame_index)
            success: bool
            frame: Optional[Any] = None
            success, frame = handler.read()

            if (not success or frame is None) and middle_frame_index > 0:
                handler.set(cv2.CAP_PROP_POS_FRAMES, 0)
                success, frame = handler.read()

            if not success or frame is None or getattr(frame, 'size', 0) == 0:
                cls._write_error('frame read failed')
                return EXIT_CODE_FAILED

            height: int = int(frame.shape[0])
            width: int = int(frame.shape[1])
            if height <= 0 or width <= 0:
                cls._write_error('invalid frame shape')
                return EXIT_CODE_FAILED

            # 帧缓冲同样保留到 os._exit：若底层内存已被 FFmpeg 破坏，提前释放也可能触发二次崩溃
            cls._retained_buffers.append(frame)
            scale: float = size / max(height, width)
            new_height: int = max(1, int(height * scale))
            new_width: int = max(1, int(width * scale))
            resized: Any = cv2.resize(frame, (new_width, new_height))
            cls._retained_buffers.append(resized)
            if not cv2.imwrite(output_path, resized):
                cls._write_error('jpeg write failed')
                return EXIT_CODE_FAILED
            return 0
        except Exception as error:
            cls._write_error(f'{type(error).__name__}: {error}')
            return EXIT_CODE_FAILED

    @classmethod
    def main(cls) -> None:
        """
        用途说明：解析命令行参数并执行视频缩略图生成，结束后直接退出子进程。
        入参说明：无；参数依次为视频路径、输出路径、最大边长。
        返回值说明：无；始终通过 os._exit 返回退出码。
        """
        cls._limit_process_resources()
        # 原生崩溃时把 Python 调用栈写入标准错误，父进程会连同返回码记录到业务日志
        faulthandler.enable(all_threads=True)
        # 单个缩略图只需要一帧，禁用 OpenCV 内部多线程可显著降低解码内存和并发风险
        cv2.setNumThreads(1)
        try:
            if len(sys.argv) != 4:
                cls._write_error('invalid arguments')
                exit_code: int = EXIT_CODE_FAILED
            else:
                video_path: str = sys.argv[1]
                output_path: str = sys.argv[2]
                try:
                    size: int = int(sys.argv[3])
                except ValueError:
                    cls._write_error('invalid size argument')
                    os._exit(EXIT_CODE_FAILED)
                exit_code = cls.extract(video_path, output_path, size)
        except BaseException as error:
            cls._write_error(f'{type(error).__name__}: {error}')
            exit_code = EXIT_CODE_FAILED
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            # 跳过解释器清理，避免 OpenCV 原生对象在退出阶段再次触发 free(): invalid pointer
            os._exit(exit_code)


if __name__ == '__main__':
    VideoThumbnailWorker.main()
