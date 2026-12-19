import os
import threading
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import lzytools
from PySide6.QtCore import QThread

from common import function_move, function_file, function_filename, function_7zip, function_extract
from common import function_album
from common.class_7zip import Result7zip, ModelCoverFile, ModelExtract, ModelBreakFolder, Position, \
    TYPES_MODEL_EXTRACT, TYPES_MODEL_BREAK_FOLDER
from common.class_file_info import FileInfo, FileInfoList
from common.class_performance import AdaptiveSemaphore, PerformanceMonitor
from common.class_setting import ModelSetting
from components.window.window_signals import WindowSignals


class TemplateThread(WindowSignals, QThread):
    """子线程模板"""

    def __init__(self):
        super().__init__()
        self.fileinfo_task: FileInfoList = None  # 待处理的文件信息类清单
        self.passwords = list()  # 密码清单
        self.is_stop_task = False  # 是否终止任务

        # 设置项
        self.setting = ModelSetting()
        # 通用项
        self.is_read_password_from_filename: bool = False  # 是否从文件名中读取密码
        # 测试模式
        self.is_write_filename_t: bool = False  # 成功后将正确密码写入文件名
        self.write_left_part_t: str = ''
        self.write_right_part_t: str = ''
        self.write_position_t = Position.Left()
        # 解压模式
        self.cover_model: str = ''  # 解压冲突时的文件覆盖模式
        self.is_extract_to_folder: bool = False  # 是否解压到指定文件夹
        self.extract_output_path: str = ''
        self.is_filter: bool = False  # 是否过滤解压出的文件
        self.filter_rules: list = []
        self.extract_model: TYPES_MODEL_EXTRACT = None  # 解压模式
        self.is_break_folder: bool = False  # 解压后是否解散结果文件夹
        self.break_folder_model: TYPES_MODEL_BREAK_FOLDER = None
        self.is_album_rename: bool = False  # 是否为图册文件夹自动命名
        self.process_file_after_extract_success: bool = True  # 解压成功后的处理
        self.is_delete_file: bool = False  # 成功后删除源文件
        self.is_delete_file_directly: bool = False  # 删除源文件时直接删除（不进回收站）
        self.is_move_origin_file_after_success: bool = False  # 成功后移动到指定路径
        self.path_move_origin_file_after_success: str = ''
        self.is_write_password_to_filename_e: bool = False  # 成功后将正确密码写入文件名
        self.write_left_part_e: str = ''
        self.write_right_part_e: str = ''
        self.write_position_e = Position.Left()
        self.is_insert_char_after_success: bool = False  # 成功后向文件名中添加指定文本
        self.char_insert_after_success: str = ''
        self.position_insert_char_after_success = Position.Left()
        self.process_file_after_extract_failure: bool = True  # 解压失败后的处理
        self.is_move_origin_file_after_failure: bool = False  # 失败后移动到指定路径
        self.path_move_origin_file_after_failure: str = ''
        self.is_insert_char_after_failure: bool = False  # 失败后向文件名中添加指定文本
        self.char_insert_after_failure: str = ''
        self.position_insert_char_after_failure = Position.Left()
        # 并发解压（性能自适应）
        self.is_concurrent_enable: bool = True  # 是否启用并发解压
        self.concurrent_max_workers: int = 0  # 用户设定的最大并发数，0 表示自动
        self.perf_interval: float = 5.0  # 性能检测间隔（秒）
        self.concurrent_adaptive: bool = True  # 是否按实时剩余性能动态调节
        # 完整性测试
        self.is_integrity_test_enable: bool = False  # 是否启用完整性测试（逐字节 CRC 校验）
        self.integrity_max_workers: int = 0  # 完整性测试的并发数，0 表示自动
        self.integrity_interval: float = 5.0  # 完整性测试的性能检测间隔（秒）
        self.integrity_adaptive: bool = True  # 完整性测试是否按实时剩余性能动态调节
        # 临时文件模式：把解压中间产物写到快盘，完成后再移回源文件所在盘
        self.is_temp_file_mode: bool = False
        self.temp_file_mode_path: str = ''
        # 并发任务里密码进度的上报锁：多个工作线程同时 emit 会让界面上的
        # 密码进度来回乱跳，这里统一加锁，保证串行发出
        self._pw_progress_lock = threading.Lock()

    def set_task(self, task: FileInfoList):
        """设置任务清单"""
        print('设置任务清单')
        self.fileinfo_task = task

    def set_passwords(self, passwords: list):
        """设置密码清单"""
        print('设置密码清单')
        self.passwords = passwords.copy()

        # 强制插入虚拟密码到列表首位
        if function_7zip.FAKE_PASSWORD in self.passwords:
            self.passwords.remove(function_7zip.FAKE_PASSWORD)
        self.passwords.insert(0, function_7zip.FAKE_PASSWORD)

    def stop_task(self):
        """终止任务"""
        self.is_stop_task = True

    def emit_password_progress(self, index: int, password: str):
        """发送当前密码的进度信息"""
        # 并发测试时多个线程会同时上报，加锁保证「序号 + 密码」成对发出，
        # 否则界面可能出现序号与密码错位
        with self._pw_progress_lock:
            self.SignalPwIndex.emit(index)
            self.SignalCurrentPw.emit(password)

    def load_setting(self):
        """加载设置项"""
        # 通用项
        self.is_read_password_from_filename = self.setting.get_read_password_from_filename_is_enable()
        # 测试模式
        self.is_write_filename_t = self.setting.get_write_filename_is_enable()
        self.write_left_part_t = self.setting.get_write_filename_left_word()
        self.write_right_part_t = self.setting.get_write_filename_right_word()
        self.write_position_t = self.setting.get_write_filename_position()
        # 解压模式
        self.cover_model = self.setting.get_model_cover()
        self.is_extract_to_folder = self.setting.get_extract_output_folder_is_enable()
        self.extract_output_path = self.setting.get_extract_output_folder_path()
        self.is_filter = self.setting.get_extract_filter_is_enable()
        self.filter_rules = self.setting.get_extract_filter_rules()
        self.extract_model = self.setting.get_model_extract()
        self.is_break_folder = self.setting.get_break_folder_is_enable()
        self.break_folder_model = self.setting.get_break_folder_model()
        self.is_delete_file = self.setting.get_delete_file_is_enable()
        self.is_delete_file_directly = self.setting.get_delete_file_directly()
        self.is_move_origin_file_after_success = self.setting.get_move_origin_file_after_success_is_enable()
        self.path_move_origin_file_after_success = self.setting.get_move_origin_file_after_success_path()
        self.is_write_password_to_filename_e = self.setting.get_write_filename_after_extract_success_is_enable()
        self.write_left_part_e = self.setting.get_write_filename_left_word()
        self.write_right_part_e = self.setting.get_write_filename_right_word()
        self.write_position_e = self.setting.get_write_filename_position()
        self.is_insert_char_after_success = self.setting.get_insert_char_to_filename_after_success_is_enable()
        self.char_insert_after_success = self.setting.get_insert_char_to_filename_after_success_char()
        self.position_insert_char_after_success = self.setting.get_insert_char_to_filename_after_success_position()
        self.is_move_origin_file_after_failure = self.setting.get_move_origin_file_after_failure_is_enable()
        self.path_move_origin_file_after_failure = self.setting.get_move_origin_file_after_failure_path()
        self.is_insert_char_after_failure = self.setting.get_insert_char_to_filename_after_failure_is_enable()
        self.char_insert_after_failure = self.setting.get_insert_char_to_filename_after_failure_char()
        self.position_insert_char_after_failure = self.setting.get_insert_char_to_filename_after_failure_position()
        # 并发解压
        self.is_concurrent_enable = self.setting.get_concurrent_extract_is_enable()
        self.concurrent_max_workers = self.setting.get_concurrent_extract_max_workers()
        self.perf_interval = float(self.setting.get_concurrent_extract_check_interval())
        self.concurrent_adaptive = self.setting.get_concurrent_extract_adaptive()
        # 完整性测试
        self.is_integrity_test_enable = self.setting.get_integrity_test_is_enable()
        self.integrity_max_workers = self.setting.get_integrity_test_max_workers()
        self.integrity_interval = float(self.setting.get_integrity_test_check_interval())
        self.integrity_adaptive = self.setting.get_integrity_test_adaptive()
        # 临时文件模式
        self.is_temp_file_mode = self.setting.get_temp_file_mode_is_enable()
        self.temp_file_mode_path = self.setting.get_temp_file_mode_path()
        # 图册自动重命名
        self.is_album_rename = self.setting.get_album_rename_is_enable()

    def _write_to_filename(self, file_info: FileInfo, password: str):
        """将密码写入文件名，位置和字符沿用测试模式的设置项"""
        # 如果密码为虚拟密码，则不进行写入
        if password == function_7zip.FAKE_PASSWORD:
            return
        # 组合密码部分
        position = self.write_position_t
        left_part = self.write_left_part_t
        right_part = self.write_right_part_t
        if isinstance(position, Position.Left) and not right_part:  # 防止密码与文件名之间没有间隔符号
            right_part = ' '
        elif isinstance(position, Position.Right) and not left_part:
            left_part = ' '
        pw_part = f'{left_part}{password}{right_part}'

        # 需要重命名的文件列表（写入文件名时，如果是分卷压缩文件组，则写入组中所有的文件）
        if file_info.related_files:
            files_need_to_change = list(file_info.related_files)
        else:
            files_need_to_change = [file_info.filepath]

        # 执行重命名
        for file in files_need_to_change:
            if not os.path.exists(file):
                continue

            dirpath = os.path.dirname(file)
            filename = os.path.basename(file)
            filetitle = function_filename.get_filetitle(filename)
            extension = filename.replace(filetitle, '', 1)
            # 组合新的文件名
            if isinstance(position, Position.Left):
                new_filename = f'{pw_part}{filetitle}{extension}'
            elif isinstance(position, Position.Right):
                new_filename = f'{filetitle}{pw_part}{extension}'
            else:
                raise Exception('位置参数错误')

            if new_filename == filename:
                continue
            new_filepath = os.path.join(dirpath, new_filename)
            if os.path.exists(new_filepath):
                filetitle_new, extension_new = os.path.splitext(new_filename)
                new_filename = lzytools.file.create_nodup_filename_standard_digital_suffix(
                    filetitle=filetitle_new,
                    check_dirpath=dirpath,
                    filename_extension=extension_new
                )
                new_filepath = os.path.join(dirpath, new_filename)
            os.rename(file, new_filepath)

    def _run_command_l_with_fake_password(self, file: str):
        """使用虚拟密码进行 l 指令测试，根据返回结果决定后续指令的使用
        :return:True，可以使用l指令进行测试
               False，不能使用l指令进行测试
               Result7zip类，测试出错，返回错误结果"""
        # 关闭完整性测试时不再做这趟探测：l 只在文件头加密时才能判定密码，
        # 而 t 对加密/未加密文件头都能准确判定，所以关闭后直接走 t 即可，
        # 省掉这一次额外的 7z 调用（本机实测每文件约 75ms）。
        if not self.is_integrity_test_enable:
            return False
        self.StepInfo.emit('压缩文件完整性测试...')
        _7ZIP_PATH = function_7zip.get_7zip_path()
        test_result = function_7zip.process_7zip_l(_7ZIP_PATH, file, function_7zip.FAKE_PASSWORD)

        # Success 表示不信任 l 指令结果；WrongPassword 表示可以继续用 l 指令
        if isinstance(test_result, Result7zip.Success):
            return False
        if isinstance(test_result, Result7zip.WrongPassword):
            return True

        # 其他致命错误直接返回，终止后续操作
        fatal_results = (Result7zip.WrongFiletype, Result7zip.Skip, Result7zip.Warning, Result7zip.MissingVolume,
                         Result7zip.UnknownError, Result7zip.ErrorCommand, Result7zip.NotEnoughMemory,
                         Result7zip.UserStopped)
        if isinstance(test_result, fatal_results):
            return test_result
        return False

    def _insert_used_pw(self, password: str):
        """插入本次使用过的密码到密码列表中"""
        if password == function_7zip.FAKE_PASSWORD:
            return
        if password in self.passwords:
            self.passwords.remove(password)
        self.passwords.insert(1, password)

class ThreadTest(TemplateThread):
    """测试子线程"""

    # 关掉完整性测试时，只有「省下的解密量」足够大才值得去挑内部文件。
    # 实测：错误密码停在第一个块约 70ms，与包体积无关；只有命中正确密码
    # 才需要解密全部数据（非固实：60MB 113ms / 150MB 147ms / 300MB 218ms）。
    # 所以整个流程里全量校验的额外开销只出现一次，等于「总解压量 - 单文件大小」。
    # 挑内部文件本身要多跑一次 l（约 67ms），这笔固定成本必须能被上面省下的量覆盖。
    SELECT_INSIDE_MIN_SAVING = 160 * 1048576
    # 先用压缩包体积做一次零成本预筛：包太小根本不可能省回列举开销，
    # 直接走全量，连 l 都不启动（否则光判断就要白付约 67ms）。
    # 必须与上面的节省门槛对齐：若预筛宽松于节省门槛，就会出现
    # 「跑完 l 才发现不值得」的情形，那 67ms 纯粹白烧（实测 150MB 掉到 0.90x）。
    SELECT_INSIDE_MIN_ARCHIVE = SELECT_INSIDE_MIN_SAVING

    def __init__(self):
        super().__init__()

    def run(self):
        # 同 ThreadExtract.run：异常兜底，保证 SignalFinish 一定发出
        try:
            self._run_task()
        except Exception as error:
            print('测试任务出现未预期异常：', repr(error))
            traceback.print_exc()
        finally:
            self.SignalFinish.emit(self.fileinfo_task)

    def _run_task(self):
        print('执行测试子线程')
        self.is_stop_task = False
        self.SignalStart.emit()
        self.SignalPwCount.emit(len(self.passwords))
        self.SignalTaskCount.emit(self.fileinfo_task.count())

        # 多文件时并发：密码测试的繁重工作全在 7z.exe 子进程里，Python 侧只是
        # 阻塞读输出，多文件同时跑能把多核用满。并发数为 1（用户显式指定）或
        # 只有一个文件时保持串行，避免无意义的线程调度开销。
        if self.fileinfo_task.count() > 1 and self.integrity_max_workers != 1:
            self._run_task_concurrent()
            return

        for index, file_info in enumerate(self.fileinfo_task.get_file_infos(), start=1):
            if self.is_stop_task:
                break

            self.SignalTaskIndex.emit(index)
            file_info: FileInfo
            file_first = file_info.filepath
            self.SignalCurrentFile.emit(file_first)
            print('当前处理的文件：', file_first)
            test_result = self.test_file(file_first, self.passwords)
            self._finalize_test(file_info, test_result)

    def _finalize_test(self, file_info: FileInfo, test_result):
        """测试结果收尾：改密码列表、写文件名、回填结果、发信号

        这些操作会改动共享状态（self.passwords）或做文件重命名，
        因此统一放在主线程串行执行，工作线程只负责跑 7z。
        """
        # 如果结果为成功，则进行进一步操作
        if isinstance(test_result, Result7zip.Success):
            # 将本次使用过的密码插入到密码列表中
            self._insert_used_pw(test_result.password)
            # 是否将密码写入文件名
            if self.is_write_filename_t:
                right_password = test_result.password
                self._write_to_filename(file_info, right_password)

        # 将结果写入文件信息类，并发送信号
        file_info.set_7zip_result(test_result)
        if isinstance(test_result, Result7zip.Success):
            file_info.set_password(test_result.password)

        self.SignalResult.emit(file_info)

    def _run_task_concurrent(self):
        """完整性测试并发：多个 7z 子进程同时校验不同文件，主线程负责收尾"""
        infos = self.fileinfo_task.get_file_infos()
        total = len(infos)
        print(f'并发完整性测试模式：共 {total} 个文件，检测间隔 {self.integrity_interval}s')

        monitor = PerformanceMonitor(interval=self.integrity_interval,
                                     max_workers=self.integrity_max_workers)
        if self.integrity_adaptive:
            initial_limit = monitor.get_worker_limit(force_sample=True)
        else:
            initial_limit = monitor.get_hard_limit()
        semaphore = AdaptiveSemaphore(initial_limit)
        stop_event = threading.Event()
        finished_count = 0
        # 密码清单在收尾时会被 _insert_used_pw 改动，工作线程不能直接迭代它，
        # 这里先取一份不可变快照，保证并发期间读到的密码序列稳定
        passwords_snapshot = tuple(self.passwords)

        def _worker(file_info):
            """工作线程：只做 7z 密码测试，不碰共享状态"""
            try:
                if not semaphore.acquire(stop_event):
                    return Result7zip.UserStopped()
                try:
                    if stop_event.is_set():
                        return Result7zip.UserStopped()
                    return self.test_file(file_info.filepath, passwords_snapshot)
                finally:
                    semaphore.release()
            except Exception as error:
                print('并发测试任务出现异常：', repr(error))
                traceback.print_exc()
                return Result7zip.UnknownError(f'{type(error).__name__}: {error}')

        pool_size = min(monitor.get_hard_limit(), total)
        executor = ThreadPoolExecutor(max_workers=max(1, pool_size),
                                      thread_name_prefix='itest')
        future_map = {}
        try:
            for file_info in infos:
                if self.is_stop_task:
                    stop_event.set()
                    break
                future = executor.submit(_worker, file_info)
                future_map[future] = file_info

            remaining = set(future_map)
            last_check = time.monotonic()
            while remaining:
                if self.is_stop_task:
                    stop_event.set()
                    semaphore.wake_all()

                done, _ = wait(remaining, timeout=0.2,
                               return_when=FIRST_COMPLETED)
                if not done:
                    if time.monotonic() - last_check >= self.integrity_interval:
                        last_check = time.monotonic()
                        self._adjust_integrity_concurrency(monitor, semaphore)
                    continue

                for future in done:
                    remaining.discard(future)
                    file_info = future_map[future]
                    try:
                        test_result = future.result()
                    except Exception as error:
                        print('读取并发测试结果失败：', repr(error))
                        traceback.print_exc()
                        test_result = Result7zip.UnknownError(
                            f'{type(error).__name__}: {error}')

                    finished_count += 1
                    self.SignalTaskIndex.emit(finished_count)
                    self.SignalCurrentFile.emit(file_info.filepath)
                    self._finalize_test(file_info, test_result)

                last_check = time.monotonic()
                self._adjust_integrity_concurrency(monitor, semaphore)
        finally:
            stop_event.set()
            semaphore.wake_all()
            executor.shutdown(wait=True, cancel_futures=True)

    def _adjust_integrity_concurrency(self, monitor, semaphore):
        """按实时剩余性能调整完整性测试的并发上限"""
        if not self.integrity_adaptive:
            return
        limit = monitor.get_worker_limit()
        if limit != semaphore.limit:
            old = semaphore.limit
            semaphore.set_limit(limit)
            print(f'完整性测试并发上限调整：{old} -> {limit}（{monitor.describe()}）')
        self.SignalPerformance.emit(monitor.describe())

    def test_passwords(self, filepath: str, passwords: list, command: str, inside_path: str):
        """用指定的 7zip 命令逐个测试密码，返回第一个非密码错误的结果"""
        final_result = Result7zip.WrongPassword()
        _7ZIP_PATH = function_7zip.get_7zip_path()
        for index, password in enumerate(passwords, start=1):
            if self.is_stop_task:
                break
            self.emit_password_progress(index, password)
            if command == 'l':
                final_result = function_7zip.process_7zip_l(_7ZIP_PATH, filepath, password, inside_path)
            else:
                final_result = function_7zip.process_7zip_t(_7ZIP_PATH, filepath, password, inside_path)
            if not isinstance(final_result, Result7zip.WrongPassword):
                break
        return final_result

    def test_file(self, filepath: str, passwords: list):
        """测试指定文件"""
        if not os.path.exists(filepath):
            return Result7zip.Skip()

        # 并发时多个任务共用同一份密码清单，这里复制一份，
        # 避免某文件从文件名解析出的密码被别处同时读写
        local_passwords = list(passwords)

        # 根据选项提取文件名中可能存在的密码
        if self.is_read_password_from_filename:
            filetitle = function_filename.get_filetitle(os.path.basename(filepath))
            pws_filename = function_filename.read_password_from_filename(filetitle)
            for password in pws_filename:
                if password and password not in local_passwords:
                    local_passwords.append(password)

        # 完整性测试开关决定「校验范围」，两者都能准确判定密码：
        #   开启：t 不带内部路径 —— 把整个包解开逐字节比对 CRC，真正校验完整性；
        #   关闭：t 带内部最小文件 —— 只校验一个文件，足以判定密码对错。
        # 这里不用 l 判密码：实测文件头未加密（真实素材的常态）时，
        # l 对任何错误密码都返回 Success，会把错密码当对的，绝不能用来判定。
        #
        # 关闭时并非总能更快，实测数据：
        #   固实包 20MB 全量 87ms / 单文件 91ms，还额外要 67ms 取最小文件，反而更慢；
        #   固实包 400MB 全量 254ms / 单文件 74ms，此时才明显划算。
        # 固实包内每个文件都要从块首解压，单文件校验省不掉解压量，而挑文件本身
        # 要多启动一次 7z（约 70ms）。所以只有「非固实」且「包足够大」时才用单文件，
        # 其余情况保持全量，确保关掉开关永远不会比开启更慢。
        if self.is_integrity_test_enable:
            inside_path = ''
            print('完整性测试已开启：全量校验压缩包')
        else:
            inside_path = self._get_fast_test_inside_path(filepath)

        return self.test_passwords(filepath, local_passwords, 't', inside_path)

    def _get_fast_test_inside_path(self, filepath: str) -> str:
        """挑选用于快速校验的内部文件；不值得时返回空串表示全量校验"""
        # 第一道闸门：零成本预筛。包不够大就不可能省回列举开销，
        # 直接全量，连 l 都不启动——否则光是「判断该不该用」就已亏掉 67ms。
        try:
            archive_size = os.path.getsize(filepath)
        except OSError:
            archive_size = 0
        if archive_size < self.SELECT_INSIDE_MIN_ARCHIVE:
            print(f'完整性测试已关闭：包体积 {archive_size / 1048576:.1f}MB 偏小，'
                  f'直接全量校验')
            return ''

        smallest, is_solid, smallest_size, total_size = \
            function_7zip.get_archive_test_target(filepath)
        if not smallest:
            print('完整性测试已关闭：拿不到内部文件列表，改为全量校验')
            return ''

        if is_solid:
            # 固实包内的文件同属一个压缩块，只校验一个文件也要从块首解压，
            # 实测并不比全量便宜，额外列举纯属浪费
            print('完整性测试已关闭：固实压缩包单文件校验无法省时，改为全量校验')
            return ''

        # 只有命中正确密码时才需要解密全部数据，故收益 = 总解压量 - 单文件大小
        saving = total_size - smallest_size
        if saving < self.SELECT_INSIDE_MIN_SAVING:
            print(f'完整性测试已关闭：可省解密量 {saving / 1048576:.1f}MB 偏小，'
                  f'抵不过列举开销，改为全量校验')
            return ''

        print(f'完整性测试已关闭：仅校验内部最小文件 {smallest!r}')
        return smallest


class ThreadExtract(TemplateThread):
    """解压子线程"""

    def __init__(self):
        super().__init__()
        self.last_temp_folder = ''  # 上一个任务的临时文件夹，用于判断是否删除临时文件夹

    def run(self):
        # 整个任务体做异常兜底：任何未预期的异常如果直接抛出线程，
        # 会跳过 SignalFinish，界面就会一直卡在「处理中」无法结束。
        try:
            self._run_task()
        except Exception as error:
            print('解压任务出现未预期异常：', repr(error))
            traceback.print_exc()
        finally:
            # 结束后删除最后一个临时文件夹
            try:
                self.delete_empty_temp_folder(self.last_temp_folder)
            except Exception as error:
                print('清理临时文件夹失败：', repr(error))
            self.last_temp_folder = ''
            # 结束后发送结束信号
            self.SignalFinish.emit(self.fileinfo_task)

    def _run_task(self):
        print('执行解压子线程')
        self.is_stop_task = False
        self.SignalStart.emit()
        self.SignalPwCount.emit(len(self.passwords))
        self.SignalTaskCount.emit(self.fileinfo_task.count())

        # 临时文件模式下先把本批次各包在快盘上遗留的临时目录收干净：
        # 并发后缀是动态分配的，上一次用了哪些后缀这一轮无从得知，
        # 只能按包名前缀扫描，否则这些目录会一直堆在快盘上。
        if self.is_temp_file_mode:
            for file_info in self.fileinfo_task.get_file_infos():
                self._cleanup_stale_work_dirs(file_info.filepath)

        # 仅当文件数大于 1 时并发才有意义；单文件走原串行路径，避免无谓开销
        if self.is_concurrent_enable and self.fileinfo_task.count() > 1:
            self._run_task_concurrent()
            return

        for index, file_info in enumerate(self.fileinfo_task.get_file_infos(), start=1):
            if self.is_stop_task:
                break

            self.SignalTaskIndex.emit(index)
            file_info: FileInfo
            file_first = file_info.filepath
            self.SignalCurrentFile.emit(file_first)
            print('当前处理的文件：', file_first)

            # 判断是否需要创建/删除临时文件夹
            # 必须与 _extract_to_temp 使用同一套路径来源：
            # 临时文件模式下临时目录在快盘，若这里仍按目标目录推算，
            # 清掉的会是目标目录下的一个并不存在的路径，真正的临时目录会残留。
            guess_temp_folder = self._get_temp_folder_for(file_first)
            if self.last_temp_folder and self.last_temp_folder.lower() != guess_temp_folder.lower():
                self.delete_empty_temp_folder(self.last_temp_folder)
            else:
                self.clear_empty_temp_folder(self.last_temp_folder)
            self.last_temp_folder = guess_temp_folder
            # 该目录若还留着上一轮中断的数据，必须先清掉：
            # 7z 只会覆盖同名文件，残留的其它文件会混进本次结果。
            self._discard_stale_temp_folder(guess_temp_folder, file_first)

            # 执行解压
            try:
                extract_result, extract_path = self.extract_file(file_first, self.passwords)
            except Exception as error:
                # 解压过程中的非预期异常：记录真实原因，避免任务被笼统判为「未知错误」
                print('解压出现异常：', repr(error))
                traceback.print_exc()
                extract_result = Result7zip.UnknownError(f'{type(error).__name__}: {error}')
                extract_path = None

            self._process_after_extract(file_first, extract_result, extract_path)

    def _process_after_extract(self, file_first, extract_result, extract_path):
        """解压完成后的通用处理：源文件操作 + 结果上报（主线程串行执行）"""
        # 根据选项处理源文件
        file_info = self.fileinfo_task.get_file_info(file_first)
        related_files = file_info.related_files
        # 解压成功后的处理
        if self.process_file_after_extract_success and isinstance(extract_result, Result7zip.Success):
            # 成功后删除源文件
            if self.is_delete_file:
                # 直接删除时 send_to_trash=False，不进回收站；
                # 关闭时沿用原行为送入回收站，误删还能找回。
                send_to_trash = not self.is_delete_file_directly
                for i in related_files:
                    lzytools.file.delete(i, send_to_trash=send_to_trash)
            # 成功后移动到指定路径
            if self.is_move_origin_file_after_success:
                self.move_origin_files(related_files, self.path_move_origin_file_after_success)
            # 成功后将正确密码写入文件名
            if self.is_write_password_to_filename_e:
                self._write_to_filename(file_info, extract_result.password)
            # 成功后向文件名中添加指定文本
            if self.is_insert_char_after_success:
                self.insert_char_to_filename(related_files, self.char_insert_after_success,
                                             self.position_insert_char_after_success)

        # 解压失败后的处理
        if self.process_file_after_extract_failure and not isinstance(extract_result, Result7zip.Success):
            # 失败后移动到指定路径
            if self.is_move_origin_file_after_failure:
                self.move_origin_files(related_files, self.path_move_origin_file_after_failure)
            # 失败后向文件名中添加指定文本
            if self.is_insert_char_after_failure:
                self.insert_char_to_filename(related_files, self.char_insert_after_failure,
                                             self.position_insert_char_after_failure)

        # 将结果写入文件信息类，并发送信号
        file_info.set_7zip_result(extract_result)
        if isinstance(extract_result, Result7zip.Success):
            file_info.set_password(extract_result.password)
            file_info.set_extract_path(extract_path)
            # 将本次使用过的密码插入到密码列表中
            self._insert_used_pw(extract_result.password)

        self.SignalResult.emit(file_info)

    def _run_task_concurrent(self):
        """并发解压：多个 7z 子进程同时工作，主线程负责收尾与信号。

        为什么用线程而不是多进程：解压的繁重工作全部发生在 7z.exe
        外部进程里，Python 侧只是阻塞读取输出，阻塞 I/O 会释放 GIL。
        本机实测 4 并发下线程池 2.65x、进程池 1.73x，线程池更快且
        完全避开 spawn 重新导入、pickle、打包 freeze_support 等风险。
        """
        infos = self.fileinfo_task.get_file_infos()
        total = len(infos)
        print(f'并发解压模式：共 {total} 个文件，检测间隔 {self.perf_interval}s')

        monitor = PerformanceMonitor(interval=self.perf_interval,
                                     max_workers=self.concurrent_max_workers)
        # 关闭自适应时使用固定的并发数（用户设定值，0 则自动），
        # 开启自适应时才按实时剩余性能计算初始值。
        if self.concurrent_adaptive:
            initial_limit = monitor.get_worker_limit(force_sample=True)
        else:
            initial_limit = monitor.get_hard_limit()
        semaphore = AdaptiveSemaphore(initial_limit)
        stop_event = threading.Event()
        finished_count = 0

        def _worker(index, file_info):
            """工作线程：只做解压到临时目录，把所有收尾工作交回主线程"""
            try:
                if not semaphore.acquire(stop_event):
                    # 用户停止：返回一个明确的中断结果，保证每个任务都有结局
                    return Result7zip.UserStopped(), None
                try:
                    if stop_event.is_set():
                        return Result7zip.UserStopped(), None
                    filepath = file_info.filepath
                    print(f'[并发] 开始处理：{filepath}')
                    # 为每个任务分配唯一的临时目录后缀，避免相互覆盖
                    temp_suffix = f'_{index}'
                    return self._extract_file_to_temp(filepath, self.passwords, temp_suffix)
                finally:
                    semaphore.release()
            except Exception as error:
                print('并发任务出现异常：', repr(error))
                traceback.print_exc()
                return Result7zip.UnknownError(f'{type(error).__name__}: {error}'), None

        # 线程池大小按「硬上限」创建，而不是初始并发上限：
        # 实际同时运行的数量由 AdaptiveSemaphore 控制，若这里按初始值建池，
        # 之后自适应想扩容时会因为没有空闲线程而失效。
        pool_size = min(monitor.get_hard_limit(), total)
        executor = ThreadPoolExecutor(max_workers=max(1, pool_size),
                                      thread_name_prefix='extract')
        # future -> (index, file_info)，用于在完成时取回任务信息
        future_map = {}
        try:
            for index, file_info in enumerate(infos, start=1):
                if self.is_stop_task:
                    stop_event.set()
                    break
                future = executor.submit(_worker, index, file_info)
                future_map[future] = (index, file_info)

            # 主线程循环：以 future 完成事件驱动，每个提交的任务必定产出
            # 一条结果，不会因为计数与任务数不一致而漏报或多报。
            remaining = set(future_map)
            last_check = time.monotonic()
            while remaining:
                if self.is_stop_task:
                    stop_event.set()
                    semaphore.wake_all()

                done, _ = wait(remaining, timeout=0.2,
                               return_when=FIRST_COMPLETED)
                if not done:
                    # 没有任务完成时，按设定间隔重新采样性能并调整并发
                    if time.monotonic() - last_check >= self.perf_interval:
                        last_check = time.monotonic()
                        self._adjust_concurrency(monitor, semaphore, stop_event)
                    continue

                for future in done:
                    remaining.discard(future)
                    index, file_info = future_map[future]

                    try:
                        extract_result, temp_info = future.result()
                    except Exception as error:
                        print('读取并发任务结果失败：', repr(error))
                        traceback.print_exc()
                        extract_result = Result7zip.UnknownError(
                            f'{type(error).__name__}: {error}')
                        temp_info = None

                    finished_count += 1
                    self.SignalTaskIndex.emit(finished_count)
                    filepath = file_info.filepath
                    self.SignalCurrentFile.emit(filepath)

                    # 收尾：移动到目标位置 + 解散文件夹（主线程串行，避免改名竞争）
                    extract_path = None
                    if temp_info is not None:
                        try:
                            extract_path = self._finalize_extract(temp_info)
                        except Exception as error:
                            print('移出临时文件夹失败：', repr(error))
                            traceback.print_exc()
                            extract_result = Result7zip.UnknownError(
                                f'{type(error).__name__}: {error}')
                            extract_path = None

                    self._process_after_extract(filepath, extract_result, extract_path)

                # 每完成一批就重新评估并发上限，让调度快速响应负载变化
                last_check = time.monotonic()
                self._adjust_concurrency(monitor, semaphore, stop_event)
        finally:
            stop_event.set()
            semaphore.wake_all()
            # 不再等待未开始的任务，但已在运行的 7z 由终止流程处理
            executor.shutdown(wait=True, cancel_futures=True)

    def _extract_file_to_temp(self, filepath, passwords, temp_suffix):
        """并发路径的密码尝试与解压：只解压到临时目录，不做收尾"""
        if not os.path.exists(filepath):
            return Result7zip.Skip(), None

        # 从文件名读取密码（并发时每个任务用自己的密码副本，避免相互污染）
        local_passwords = list(passwords)
        if self.is_read_password_from_filename:
            _filetitle = function_filename.get_filetitle(os.path.basename(filepath))
            for _pw in function_filename.read_password_from_filename(_filetitle):
                if _pw not in local_passwords:
                    local_passwords.append(_pw)

        fake_result = self._run_command_l_with_fake_password(filepath)
        if fake_result is True:
            return self._extract_after_test_l_to_temp(filepath, local_passwords, temp_suffix)
        if fake_result is False:
            return self._extract_with_test_x_to_temp(filepath, local_passwords, temp_suffix)
        return fake_result, None

    def _extract_after_test_l_to_temp(self, filepath, passwords, temp_suffix):
        """l 指令测试密码，找到后用 x 解压到临时目录"""
        smallest = function_7zip.get_smallest_file_in_archive(filepath)
        final_result = None
        temp_info = None
        _7ZIP_PATH = function_7zip.get_7zip_path()
        for pw in passwords:
            if self.is_stop_task:
                break
            final_result = function_7zip.process_7zip_l(_7ZIP_PATH, filepath, pw, smallest)
            if isinstance(final_result, Result7zip.Success):
                final_result, temp_info = self._extract_to_temp(filepath, pw, temp_suffix)
                break
            if not isinstance(final_result, Result7zip.WrongPassword):
                break
        return final_result, temp_info

    def _extract_with_test_x_to_temp(self, filepath, passwords, temp_suffix):
        """直接用 x 指令尝试解压到临时目录，必要时切换为 t 指令测密码"""
        _7ZIP_PATH = function_7zip.get_7zip_path()
        if self.is_integrity_test_enable:
            # 完整性测试开启：先跑一次 t 指令量出耗时，作为后面是否切换指令的依据
            start_time = time.time()
            final_result = function_7zip.process_7zip_t(_7ZIP_PATH, filepath,
                                                        function_7zip.FAKE_PASSWORD)
            runtime_t = time.time() - start_time
        else:
            # 完整性测试关闭：跳过这趟全量 CRC 预扫描。
            # t 指令会把整个包解出来逐字节比对 CRC，仅仅为了量一个耗时基准
            # 就把包完整读一遍并不划算；x 指令本身就能验证密码是否正确
            # （密码错会直接失败），丢掉基准值不影响判密码的准确性。
            final_result = Result7zip.WrongPassword()
            runtime_t = None

        is_continue_with_t = False
        temp_info = None
        for pw in passwords:
            if self.is_stop_task or is_continue_with_t:
                break
            start_time = time.time()
            final_result, temp_info = self._extract_to_temp(filepath, pw, temp_suffix)
            runtime_x = time.time() - start_time
            if not isinstance(final_result, Result7zip.WrongPassword):
                break
            if runtime_t is not None and runtime_t < runtime_x:
                is_continue_with_t = True

        if is_continue_with_t:
            for pw in passwords:
                if self.is_stop_task:
                    break
                final_result = function_7zip.process_7zip_t(_7ZIP_PATH, filepath, pw)
                if isinstance(final_result, Result7zip.Success):
                    final_result, temp_info = self._extract_to_temp(filepath, pw, temp_suffix)
                    break
                if not isinstance(final_result, Result7zip.WrongPassword):
                    break

        return final_result, temp_info

    def _adjust_concurrency(self, monitor, semaphore, stop_event):
        """按实时剩余性能调整并发上限，并把状态上报给界面"""
        if not self.concurrent_adaptive:
            return
        if stop_event.is_set():
            return
        limit = monitor.get_worker_limit()
        if limit != semaphore.limit:
            old = semaphore.limit
            semaphore.set_limit(limit)
            print(f'并发上限调整：{old} -> {limit}（{monitor.describe()}）')
        self.SignalPerformance.emit(monitor.describe())

    def insert_char_to_filename(self, files: list, char: str, position):
        """向文件名添加指定文本，分卷压缩文件组会一起处理"""
        if not char:
            return

        for file in files:
            if not os.path.exists(file):
                continue

            dirpath = os.path.dirname(file)
            filename = os.path.basename(file)
            filetitle = function_filename.get_filetitle(filename)
            extension = filename.replace(filetitle, '', 1)
            if isinstance(position, Position.Left):
                new_filename = f'{char}{filetitle}{extension}'
            elif isinstance(position, Position.Right):
                new_filename = f'{filetitle}{char}{extension}'
            else:
                raise Exception('位置参数错误')

            if new_filename == filename:
                continue
            new_filepath = os.path.join(dirpath, new_filename)
            if os.path.exists(new_filepath):
                filetitle_new, extension_new = os.path.splitext(new_filename)
                new_filename = lzytools.file.create_nodup_filename_standard_digital_suffix(
                    filetitle=filetitle_new,
                    check_dirpath=dirpath,
                    filename_extension=extension_new
                )
                new_filepath = os.path.join(dirpath, new_filename)
            os.rename(file, new_filepath)

    def move_origin_files(self, files: list, target_dirpath: str):
        """将源文件移动到指定目录，分卷压缩文件组会一起移动"""
        print('移动')
        if not target_dirpath:
            return

        target_dirpath = os.path.normpath(target_dirpath)
        if not os.path.exists(target_dirpath):
            os.makedirs(target_dirpath, exist_ok=True)
        if not os.path.isdir(target_dirpath):
            return

        files_need_move = [file for file in files if os.path.exists(file)]
        function_file.move_file_to_folder(files_need_move, target_dirpath)

    def delete_empty_temp_folder(self, folder: str):
        """删除临时文件夹（文件夹为空时）"""
        if folder and os.path.exists(folder) and not lzytools.file.get_size(folder):
            lzytools.file.delete(folder)

    def clear_empty_temp_folder(self, folder: str):
        """清空临时文件夹（文件夹为空时）。

        lzytools.file 中并没有 clear 方法，原先一旦执行到这一行必定抛出
        AttributeError，导致批量解压同一目录下的第 2 个文件起就崩溃。
        这里改为直接删除这个空的临时文件夹（它已经为空，删除等同于清空），
        后续解压时 7zip 会按 -o 参数重新创建。
        """
        self.delete_empty_temp_folder(folder)

    def _discard_stale_temp_folder(self, temp_folder: str, archive_path: str):
        """删除临时文件夹里上一轮中断留下的残留数据

        只处理「非空」的临时目录：空的在上一步 clear_empty_temp_folder 里
        已经删掉了，这里再判断一次是为了避免多跑一次 7z 解析压缩包体积。

        不沿用残留的原因：7z 解压时只覆盖同名文件，残留目录里其它的旧文件
        不会被清除，会混进本次解压结果，用户拿到的东西就不对了。
        而重新解压本来就要完整解一遍，沿用半成品也省不下时间。
        """
        if not temp_folder or not os.path.exists(temp_folder):
            return
        try:
            if not lzytools.file.get_size(temp_folder):
                return
            info = function_extract.inspect_temp_folder(temp_folder, archive_path)
            print(f'清理残留临时文件夹：{temp_folder}'
                  f'（残留 {info["size"]} 字节 / 应有 {info["expected"]} 字节，'
                  f'源包可用={info["has_archive"]}）')
        except Exception as error:
            print('检查残留临时文件夹失败：', repr(error))
        function_extract.clear_temp_folder(temp_folder)

    def _cleanup_stale_work_dirs(self, archive_path: str):
        """临时文件模式下清扫该压缩包在快盘上遗留的所有临时子目录。

        并发运行的后缀是动态分配的，同一个包这次用 _1、下次可能用 _3。
        若只在解压时清理当前用到的那个目录，上次任务留下的其它后缀目录
        会永久堆积在快盘上，所以每处理一个包就按前缀把它们全部收掉。
        """
        temp_base = self._get_temp_base_dirpath()
        if not temp_base or not archive_path:
            return
        current = os.path.normpath(
            function_7zip.get_temp_work_dirpath(temp_base, archive_path)).lower()
        for path in function_7zip.list_temp_work_dirpaths(temp_base, archive_path):
            # 当前正要写入的目录已在 _extract_to_temp 里单独处理过，
            # 这里跳过，避免把刚写进去的数据又删一遍
            if os.path.normpath(path).lower() == current:
                continue
            print('清理遗留临时目录：', path)
            function_extract.clear_temp_folder(path)

    def extract_file(self, filepath: str, passwords: list):
        # 仅处理存在的文件
        if not os.path.exists(filepath):
            return Result7zip.Skip(), None

        # 根据选项是否提取文件名中可能存在的密码
        if self.is_read_password_from_filename:
            _filetitle = function_filename.get_filetitle(os.path.basename(filepath))
            pws_filename = function_filename.read_password_from_filename(_filetitle)
            for _pw in pws_filename:
                if _pw not in passwords:
                    passwords.append(_pw)

        # 先测试一次虚拟密码，根据测试结果选择使用的指令
        print('解压模式 执行一次虚拟密码测试')
        fake_result = self._run_command_l_with_fake_password(filepath)
        if fake_result is True:  # 可以使用l指令进行后续测试
            print('使用l指令进行密码测试，并在找到密码后进行解压')
            final_result, extract_path = self.extract_after_test_l(filepath, passwords)
        elif fake_result is False:  # 不使用lt指令，直接使用x指令尝试解压
            print('直接使用x指令尝试解压')
            final_result, extract_path = self.extract_with_test_x(filepath, passwords)
        else:  # 压缩文件存在致命错误，不进行后续操作
            print('虚拟密码测试检测出文件存在问题，不进行后续测试')
            final_result = fake_result
            extract_path = None

        return final_result, extract_path

    def extract_after_test_l(self, filepath: str, passwords: list):
        """使用l命令进行测试，并在搜索到正确密码后执行解压操作，返回最终结果类"""
        # 提取内部最小的文件路径，l或t可以仅测试其中一个文件，以加快速度
        self.StepInfo.emit('压缩文件完整性测试...')
        smallest_file_path_inside = function_7zip.get_smallest_file_in_archive(filepath)
        # 先测试，找到密码后再解压
        final_result = None  # 最终结果
        extract_path = None  # 如果成功处理，则为解压后最终的路径
        for index_pw, pw in enumerate(passwords, start=1):
            if self.is_stop_task:
                break

            self.emit_password_progress(index_pw, pw)
            _7ZIP_PATH = function_7zip.get_7zip_path()
            final_result = function_7zip.process_7zip_l(_7ZIP_PATH, filepath, pw,
                                                        smallest_file_path_inside)
            # 搜索到正确密码后解压；遇到其他报错则直接中断
            if isinstance(final_result, Result7zip.Success):
                final_result, extract_path = self.extract(filepath, pw)
                break
            if not isinstance(final_result, Result7zip.WrongPassword):
                break

        return final_result, extract_path

    def extract_with_test_x(self, filepath: str, passwords: list):
        """使用x指令进行密码测试，并返回最终结果类"""
        # 进行一次特殊处理，有些内部文件名未加密的压缩文件，在使用x命令测试时会遍历所有文件，而不是仅检查其中的一部分文件，在这种情况下使用t命令的速度更快
        # 所以先用虚拟密码和t指令测试一次，计算其耗时，再和后续的x指令耗时相比较，如果t指令耗时较短则使用t指令进行后续测试
        _7ZIP_PATH = function_7zip.get_7zip_path()
        if self.is_integrity_test_enable:
            start_time = time.time()
            self.StepInfo.emit('压缩文件完整性测试...')
            final_result = function_7zip.process_7zip_t(_7ZIP_PATH, filepath,
                                                        function_7zip.FAKE_PASSWORD)
            runtime_t = time.time() - start_time  # t命令的耗时
        else:
            # 关闭完整性测试：省掉这趟全量 CRC 预扫描（理由同 _extract_with_test_x_to_temp）
            self.StepInfo.emit('正在尝试解压...')
            final_result = Result7zip.WrongPassword()
            runtime_t = None

        is_continue_with_t = False  # 如果t命令耗时更短则使用t指令进行后续操作
        extract_path = None  # 如果成功处理，则为解压后最终的路径
        # 使用x命令解压
        for index_pw, pw in enumerate(passwords, start=1):
            if self.is_stop_task:
                break

            if is_continue_with_t:
                break

            self.emit_password_progress(index_pw, pw)
            start_time = time.time()
            final_result, extract_path = self.extract(filepath, pw)
            runtime_x = time.time() - start_time  # x命令的耗时
            # 成功或其他报错都退出循环，仅密码错误时继续搜索
            if not isinstance(final_result, Result7zip.WrongPassword):
                break

            # 对比耗时，使用耗时更短的指令
            if runtime_t is not None and runtime_t < runtime_x:
                is_continue_with_t = True

        # 切换为t指令
        if is_continue_with_t:
            for index_pw, pw in enumerate(passwords, start=1):
                if self.is_stop_task:
                    break

                self.emit_password_progress(index_pw, pw)
                _7ZIP_PATH = function_7zip.get_7zip_path()
                final_result = function_7zip.process_7zip_t(_7ZIP_PATH, filepath, pw)
                # 搜索到正确密码后解压；遇到其他报错则直接中断
                if isinstance(final_result, Result7zip.Success):
                    final_result, extract_path = self.extract(filepath, pw)
                    break
                if not isinstance(final_result, Result7zip.WrongPassword):
                    break

        return final_result, extract_path

    def get_cover_part(self):
        """获取解压命令使用的覆盖参数"""
        if isinstance(self.cover_model, str):
            return self.cover_model
        cover_models = (ModelCoverFile.RenameOld, ModelCoverFile.RenameNew,
                        ModelCoverFile.Skip, ModelCoverFile.Overwrite)
        if isinstance(self.cover_model, cover_models):
            return self.cover_model.switch
        raise Exception('覆盖模式参数错误')

    def move_extracted_files(self, temp_folder: str, parent_folder: str, filename_origin: str):
        """根据解压模式把临时文件夹中的内容移动到目标位置"""
        if isinstance(self.extract_model, ModelExtract.Smart):
            return function_move.move_to_smart(temp_folder, parent_folder, dirname_=filename_origin)
        if isinstance(self.extract_model, ModelExtract.SameFolder):
            return function_move.move_to_same_dirname(temp_folder, parent_folder, dirname_=filename_origin)
        if isinstance(self.extract_model, ModelExtract.Direct):
            return function_move.move_to_no_deal(temp_folder, parent_folder)
        return None

    def break_result_folder(self, extract_path):
        """按设置解散解压得到的文件夹"""
        if not self.is_break_folder:
            return extract_path
        self.StepInfo.emit('解压完成，解散文件夹中...')
        if not os.path.isdir(extract_path):
            return extract_path
        if isinstance(self.break_folder_model, ModelBreakFolder.MoveToTop):
            return function_file.break_folder_top(extract_path)
        if isinstance(self.break_folder_model, ModelBreakFolder.MoveBottom):
            return function_file.break_folder_bottom(extract_path)
        if isinstance(self.break_folder_model, ModelBreakFolder.MoveFiles):
            return function_file.break_folder_files(extract_path)
        return extract_path

    def rename_album_folder(self, extract_path):
        """按设置把图册文件夹规范化命名，并重排内部图片序号。

        只处理「文件夹里只有图片」的目录，其余一律原样返回。
        「解散文件夹」会把图片散到上一级，没有文件夹可供命名，因此跳过。
        """
        if not self.is_album_rename:
            return extract_path
        if not os.path.isdir(extract_path):
            return extract_path
        if self.is_break_folder:
            return extract_path
        try:
            self.StepInfo.emit('解压完成，整理图册中...')
            info = function_album.normalize_album_folder(extract_path)
            return info['folder']
        except Exception as error:
            # 命名只是锦上添花，任何意外都不该让解压结果变成失败
            print('图册重命名失败，保留原目录：', repr(error))
            return extract_path

    def extract(self, file, password, temp_suffix='', queue_sender=None):
        """解压操作（串行路径入口，行为与旧版一致）"""
        result_7zip, temp_info = self._extract_to_temp(file, password, temp_suffix, queue_sender)
        if temp_info is None:
            return result_7zip, None
        return result_7zip, self._finalize_extract(temp_info)

    def _get_temp_base_dirpath(self):
        """返回临时文件模式使用的根目录；未启用时返回空字符串。

        临时文件模式针对「源文件在机械盘、系统盘是固态盘」的场景：
        把解压的中间产物写到快盘，只有最后一步整目录移动落在慢盘上。
        """
        if not self.is_temp_file_mode:
            return ''
        path = (self.temp_file_mode_path or '').strip()
        if path and os.path.isdir(path):
            return path
        if path:
            # 配置了目录但当前不可用（盘未挂载等）：退回系统临时目录，
            # 而不是悄悄退回慢盘，否则用户以为生效了其实没有
            print(f'临时文件模式目录不可用，改用系统临时目录：{path}')
        return function_7zip.get_system_temp_root()

    def _get_target_dirpath(self, file):
        """返回该压缩包解压成品应当落入的目录"""
        if self.is_extract_to_folder and self.extract_output_path:
            return self.extract_output_path
        return os.path.dirname(file)

    def _get_temp_folder_for(self, file):
        """返回该压缩包将使用的临时解压目录（串行路径，无并发后缀）"""
        temp_base = self._get_temp_base_dirpath()
        if temp_base:
            return function_7zip.get_temp_work_dirpath(temp_base, file)
        return function_7zip.get_temp_dirpath(self._get_target_dirpath(file))

    def _extract_to_temp(self, file, password, temp_suffix='', queue_sender=None):
        """把压缩包解压到临时文件夹，返回 (结果, 临时信息)。

        临时信息为 None 表示无需后续移动操作（失败或未产出）。
        并发模式下本方法在工作线程中执行，只碰 7zip 子进程与临时目录，
        不进行任何改名/移动等需要互斥的文件系统操作。
        """
        part_cover = self.get_cover_part()

        # 成品最终要落到这里（慢盘）
        target_dirpath = self._get_target_dirpath(file)
        # 临时工作目录可能位于另一块盘（快盘）
        temp_base = self._get_temp_base_dirpath()

        if self.is_filter and self.filter_rules:
            filter_rule = self.filter_rules
        else:
            filter_rule = []

        _7ZIP_PATH = function_7zip.get_7zip_path()
        # 先算出确切的临时目录，两条分支共用同一套「写盘前先清残留」的处理。
        # 并发时目录带唯一后缀，同一轮内互不干扰；但跨轮次会复用同一路径，
        # 上一轮中断留下的残缺数据必须在这里清掉，否则会混进本次结果。
        if temp_base:
            temp_folder = function_7zip.get_temp_work_dirpath(temp_base, file, temp_suffix)
        else:
            temp_folder = function_7zip.get_temp_dirpath(target_dirpath, temp_suffix)
        self._discard_stale_temp_folder(temp_folder, file)

        if temp_base:
            os.makedirs(temp_folder, exist_ok=True)
            result_7zip = function_7zip.process_7zip_x(_7ZIP_PATH, file, password, part_cover,
                                                       temp_folder, filter_rule,
                                                       queue_sender=queue_sender)
        else:
            result_7zip = function_7zip.progress_7zip_x_with_temp_folder(
                _7ZIP_PATH, file, password,
                cover_model=part_cover,
                output_folder=target_dirpath,
                filter_rule=filter_rule,
                temp_suffix=temp_suffix,
                queue_sender=queue_sender)

        if not isinstance(result_7zip, Result7zip.Success):
            # 用户主动终止时，删除整个临时文件夹（不论是否为空）
            if self.is_stop_task and os.path.exists(temp_folder):
                lzytools.file.delete(temp_folder)
            else:
                # 密码错误等普通失败：7z 可能已经写进了部分数据。这些数据
                # 不属于任何一次成功的解压，留着只会累积垃圾、并在下一轮
                # 同名的包复用到同一目录时混进结果，这里整体清掉。
                if os.path.exists(temp_folder):
                    lzytools.file.delete(temp_folder)
                self._delete_empty_temp_parent(temp_folder)
            return result_7zip, None

        filename_origin = function_filename.get_filetitle(os.path.basename(file))
        # 目标目录显式传递：临时文件模式下临时目录已不在目标目录内，
        # 不能再靠 os.path.dirname(tmp) 反推，否则成品会误落到临时盘。
        return result_7zip, (temp_folder, target_dirpath, filename_origin)

    def _finalize_extract(self, temp_info):
        """把临时文件夹中的内容移动到目标位置，并按设置解散文件夹。

        涉及 create_nodup_filename / 目录改名等操作，必须在主线程串行执行，
        否则并发解压到同一目录时会互相抢占文件名。
        """
        temp_folder, parent_folder, filename_origin = temp_info
        self.StepInfo.emit('解压完成，移出临时文件夹中...')
        try:
            # 临时文件模式下临时目录在快盘，目标目录可能尚不存在，
            # 必须先建好再移动，否则 shutil.move 会把它当成改名目标
            if not os.path.isdir(parent_folder):
                os.makedirs(parent_folder, exist_ok=True)
            extract_path = self.move_extracted_files(temp_folder, parent_folder, filename_origin)
            extract_path = self.break_result_folder(extract_path)
            return self.rename_album_folder(extract_path)
        finally:
            # 并发模式下每个任务的临时目录带唯一后缀，移动完内容后
            # 这里是空目录，必须立即删除，否则会在输出目录留下大量残留。
            self.delete_empty_temp_folder(temp_folder)
            # 临时文件模式下临时目录是快盘上的「唯一子目录」，
            # 内容移走后同样要清掉，否则系统临时目录会累积大量空目录。
            self._delete_empty_temp_parent(temp_folder)

    def _delete_empty_temp_parent(self, temp_folder: str):
        """清理临时文件模式下已空的临时目录。

        temp_folder 本身就是快盘根目录下按压缩包建的唯一子目录，
        内容移走后要把它删掉，否则系统临时目录会累积大量空目录。
        这里严格限定只删「根目录的直接子目录」，绝不触碰根目录本身。
        """
        if not self.is_temp_file_mode or not temp_folder:
            return
        temp_base = self._get_temp_base_dirpath()
        if not temp_base:
            return
        folder = os.path.normpath(temp_folder)
        base = os.path.normpath(temp_base)
        if folder.lower() == base.lower():
            return
        if os.path.dirname(folder).lower() != base.lower():
            return
        try:
            if os.path.isdir(folder) and not os.listdir(folder):
                os.rmdir(folder)
        except OSError as error:
            print('清理临时目录失败：', repr(error))
