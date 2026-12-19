"""实时性能探测与并发度决策。

设计依据（均为本机实测结论，见 _probe/probe_*.py）：

1. 解压的繁重工作全部发生在 7z.exe 外部进程内，Python 侧只做
   subprocess.Popen + 阻塞读输出。阻塞式 I/O 会释放 GIL，因此
   并发解压用线程池即可获得与进程池相同的（甚至更好的）加速：
   实测 4 并发下线程池 2.65x、进程池 1.73x。所以本模块服务的
   调度对象是「线程 + 7z 子进程」，不引入 multiprocessing。
2. 单次 psutil 采样约 8ms，但对短任务（单包 <1s）而言，
   检测间隔本身比采样开销更影响体验，因此间隔允许低至 2s。
3. 并行收益强依赖负载类型：
   - CPU 密集（高压缩比）-> 并行有效
   - 磁盘写入密集（大量小文件、低压缩比）-> 并行几乎无收益
   因此不能只用固定并发数，必须按「实时剩余性能」动态放行。
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

try:
    import psutil
except ImportError:  # psutil 缺失时退化为不限制，保证功能可用
    psutil = None

# 可用配额比例：只使用实时剩余性能的 90%，留 10% 余量给界面与系统
QUOTA_RATIO = 0.9

# 单个解压进程（7z.exe）的估算占用
# 7z 解压本身会多线程，但总体按「略低于一个逻辑核」估算更保守稳妥
CPU_PER_WORKER = 1.0
# 7z 解压时的内存占用与字典大小相关，按常见 64MB 字典估 256MB 上限
MEMORY_PER_WORKER_BYTES = 256 * 1024 * 1024

# 并发数上限：实测并发收益在 4 以后迅速饱和（效率跌破 50%）
MIN_WORKERS = 1
MAX_WORKERS_CAP = 8


@dataclass
class PerformanceSnapshot:
    """一次性能采样的结果"""

    cpu_percent: float  # 全系统 CPU 使用率 0~100
    memory_percent: float  # 全系统内存使用率 0~100
    available_memory: int  # 可用物理内存（字节）
    logical_cores: int  # 逻辑核心数

    @property
    def cpu_free(self) -> float:
        """CPU 剩余百分比 0~100"""
        return max(0.0, 100.0 - self.cpu_percent)

    @property
    def memory_free(self) -> float:
        """内存剩余百分比 0~100"""
        return max(0.0, 100.0 - self.memory_percent)

    def __str__(self) -> str:
        return (f'CPU {self.cpu_percent:.0f}% / 内存 {self.memory_percent:.0f}% '
                f'(可用 {self.available_memory / 1073741824:.1f}GB)')


class PerformanceMonitor:
    """按固定间隔采样系统性能，并给出建议并发数。

    决策带迟滞（hysteresis）：扩容与缩容使用不同阈值，
    且需要连续多次越限才真正改变并发数，避免进程频繁启停抖动。
    """

    def __init__(self, interval: float = 5.0, max_workers: int = 0):
        """
        :param interval: 采样间隔（秒）
        :param max_workers: 用户设定的并发上限，0 表示自动
        """
        self.interval = max(1.0, float(interval))
        self.max_workers_setting = max(0, int(max_workers))

        self._lock = threading.Lock()
        self._snapshot: PerformanceSnapshot | None = None
        self._last_sample_time = 0.0
        self._logical_cores = os.cpu_count() or 4
        self._physical_cores = self._get_physical_cores()

        # 迟滞计数：连续越限次数达到阈值才动作
        self._grow_streak = 0
        self._shrink_streak = 0
        self._current_limit = 0  # 当前允许的并发数，0 表示尚未计算
        self._streak_threshold = 2  # 连续 2 次越限才改变并发

        # 预热：psutil.cpu_percent 首次调用恒为 0，必须先做一次基线采样
        if psutil is not None:
            psutil.cpu_percent(interval=None)

    @staticmethod
    def _get_physical_cores() -> int:
        if psutil is None:
            return os.cpu_count() or 4
        try:
            return psutil.cpu_count(logical=False) or (os.cpu_count() or 4)
        except Exception:
            return os.cpu_count() or 4

    # region 采样
    def sample(self, force: bool = False) -> PerformanceSnapshot | None:
        """采样一次系统性能；未到间隔且非强制时返回上次结果"""
        now = time.monotonic()
        with self._lock:
            if (not force and self._snapshot is not None
                    and now - self._last_sample_time < self.interval):
                return self._snapshot

        if psutil is None:
            snapshot = PerformanceSnapshot(0.0, 0.0, 0, self._logical_cores)
        else:
            try:
                cpu = psutil.cpu_percent(interval=None)  # 非阻塞，读内核计数器差分
                mem = psutil.virtual_memory()
                snapshot = PerformanceSnapshot(
                    cpu_percent=float(cpu),
                    memory_percent=float(mem.percent),
                    available_memory=int(mem.available),
                    logical_cores=self._logical_cores,
                )
            except Exception:
                snapshot = PerformanceSnapshot(0.0, 0.0, 0, self._logical_cores)

        with self._lock:
            self._snapshot = snapshot
            self._last_sample_time = now
        return snapshot

    # endregion

    # region 并发度决策
    def get_hard_limit(self) -> int:
        """不考虑实时负载时的并发上限（用户设定值与实测饱和点的较小者）"""
        auto_cap = min(MAX_WORKERS_CAP, max(MIN_WORKERS, self._physical_cores))
        if self.max_workers_setting > 0:
            return min(self.max_workers_setting, MAX_WORKERS_CAP)
        return auto_cap

    def calculate_by_load(self, snapshot: PerformanceSnapshot) -> int:
        """按实时剩余性能计算理论可用并发数（取剩余性能的 90%）"""
        # CPU 维度：剩余 CPU 百分比 × 90% 可折算成多少个逻辑核
        cpu_quota = snapshot.cpu_free / 100.0 * snapshot.logical_cores * QUOTA_RATIO
        cpu_workers = int(cpu_quota / CPU_PER_WORKER)

        # 内存维度：可用内存 × 90% 可支撑多少个解压进程
        if MEMORY_PER_WORKER_BYTES > 0 and snapshot.available_memory > 0:
            mem_workers = int(snapshot.available_memory * QUOTA_RATIO / MEMORY_PER_WORKER_BYTES)
        else:
            mem_workers = self._logical_cores  # 拿不到内存信息时不限制

        # 两个维度取较小值，再受硬上限约束
        limit = min(cpu_workers, mem_workers, self.get_hard_limit())
        return max(MIN_WORKERS, limit)

    def get_worker_limit(self, force_sample: bool = False) -> int:
        """获取当前建议的并发数（含迟滞，避免频繁抖动）"""
        snapshot = self.sample(force=force_sample)
        if snapshot is None:
            return self.get_hard_limit()

        target = self.calculate_by_load(snapshot)

        with self._lock:
            if self._current_limit == 0:
                # 首次直接采用计算结果
                self._current_limit = target
                return target

            current = self._current_limit
            # 扩容：目标明显高于当前，且需连续多次确认
            if target > current:
                self._grow_streak += 1
                self._shrink_streak = 0
                if self._grow_streak >= self._streak_threshold:
                    self._current_limit = min(target, current + 1)  # 一次只加一个
                    self._grow_streak = 0
            # 缩容：目标低于当前，立即响应（负载高时不拖沓）
            elif target < current:
                self._shrink_streak += 1
                self._grow_streak = 0
                if self._shrink_streak >= 1:
                    self._current_limit = target
                    self._shrink_streak = 0
            else:
                self._grow_streak = 0
                self._shrink_streak = 0

            return self._current_limit

    def reset(self):
        """重置决策状态（新一轮任务开始时调用）"""
        with self._lock:
            self._grow_streak = 0
            self._shrink_streak = 0
            self._current_limit = 0

    # endregion

    def describe(self) -> str:
        """用于日志输出的当前状态描述"""
        snapshot = self.sample()
        limit = self.get_worker_limit()
        if snapshot is None:
            return f'并发上限 {limit}'
        return f'{snapshot} -> 允许并发 {limit}'


class AdaptiveSemaphore:
    """可动态调整上限的信号量（标准库 Semaphore 不支持缩容）。

    用条件变量实现：acquire 时若当前活跃数已达上限则等待；
    上限下调时不会强行中断已运行的任务，只阻止新的进入。
    """

    def __init__(self, limit: int = 1):
        self._cond = threading.Condition()
        self._limit = max(1, int(limit))
        self._active = 0

    @property
    def limit(self) -> int:
        with self._cond:
            return self._limit

    @property
    def active(self) -> int:
        with self._cond:
            return self._active

    def set_limit(self, limit: int):
        """调整上限，提高时唤醒等待者"""
        limit = max(1, int(limit))
        with self._cond:
            if limit == self._limit:
                return
            self._limit = limit
            if limit > self._active:
                self._cond.notify_all()

    def acquire(self, stop_event: threading.Event | None = None,
                timeout: float | None = None, poll: float = 0.2) -> bool:
        """获取一个名额。

        :param stop_event: 被置位时立即放弃获取并返回 False
        :param timeout: 最长等待时间（秒），None 表示一直等到有名额为止。
                        注意这是「总超时」，不会因为期间被唤醒而重置。
        :param poll: 内部循环的唤醒步长，用于及时响应上限变化与停止请求
        :return: 是否成功获得名额
        """
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)

        with self._cond:
            while self._active >= self._limit:
                if stop_event is not None and stop_event.is_set():
                    return False
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    self._cond.wait(timeout=min(poll, remaining))
                else:
                    self._cond.wait(timeout=poll)
                if stop_event is not None and stop_event.is_set():
                    return False
            self._active += 1
            return True

    def release(self):
        """释放一个名额"""
        with self._cond:
            if self._active > 0:
                self._active -= 1
            self._cond.notify_all()

    def wake_all(self):
        """唤醒所有等待者（停止任务时使用）"""
        with self._cond:
            self._cond.notify_all()
