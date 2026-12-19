"""主线程卡死自诊断：后台看门狗定期检查主线程心跳，一旦主线程超过阈值
没响应，就把所有线程的调用栈转储到程序目录下，便于定位现场已消失的卡死问题。

只在主线程长时间无响应时写一次文件，正常运行时开销可忽略。
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback

# 主线程无响应超过该秒数判定为卡死
HANG_THRESHOLD = 3.0
# 检查间隔（秒）
CHECK_INTERVAL = 1.0


class HangWatchdog:
    """监控主线程心跳，卡死时转储全部线程调用栈"""

    def __init__(self, dump_dir: str | None = None) -> None:
        self._last_beat = time.time()
        self._running = False
        self._thread: threading.Thread | None = None
        self._dumped = False
        self._dump_dir = dump_dir or self._default_dump_dir()

    @staticmethod
    def _default_dump_dir() -> str:
        """程序所在目录；打包后取 exe 所在目录，源码运行取入口脚本目录"""
        exe = os.path.abspath(sys.argv[0] or sys.executable)
        folder = os.path.dirname(exe)
        return folder or os.getcwd()

    def beat(self) -> None:
        """主线程心跳：由主线程的定时器周期调用"""
        self._last_beat = time.time()
        self._dumped = False

    def start(self) -> None:
        """启动看门狗线程"""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._loop, daemon=True, name='HangWatchdog')
        self._thread.start()

    def stop(self) -> None:
        """停止看门狗"""
        self._running = False

    def _loop(self) -> None:
        while self._running:
            time.sleep(CHECK_INTERVAL)
            lag = time.time() - self._last_beat
            if lag <= HANG_THRESHOLD or self._dumped:
                continue
            self._dumped = True
            self._dump(lag)

    def _dump(self, lag: float) -> None:
        """把所有线程的调用栈写入文件"""
        stamp = time.strftime('%Y%m%d_%H%M%S')
        path = os.path.join(self._dump_dir, f'hang_dump_{stamp}.txt')
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(f'主线程已无响应 {lag:.1f} 秒\n')
                f.write(f'时间：{time.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 70 + '\n\n')
                main_ident = threading.main_thread().ident
                for tid, frame in sys._current_frames().items():
                    tag = '（主线程）' if tid == main_ident else ''
                    f.write(f'--- 线程 {tid} {tag} ---\n')
                    f.write(''.join(traceback.format_stack(frame)))
                    f.write('\n')
            print(f'[看门狗] 检测到主线程卡死 {lag:.1f} 秒，已转储：{path}')
        except Exception as error:  # 诊断功能本身绝不能影响程序
            print(f'[看门狗] 转储失败：{error!r}')
