import os
import shutil
import time

from common.class_7zip import Result7zip
from common.class_file_info import FileInfo
from common.function_7zip import FAKE_PASSWORD

HISTORY_FILE = 'history.txt'
HISTORY_CACHE = 'history_cache'  # 历史记录以每日的文件备份保存
SEPARATOR = '-' * 20 + '\n'  # 间隔符
DATE_FORMAT = '%Y-%m-%d'
DATETIME_FORMAT = '%Y-%m-%d %H:%M:%S'
NO_PASSWORD_TEXT = '无密码'


def _get_today():
    """获取当天日期字符串"""
    return time.strftime(DATE_FORMAT, time.localtime())


def _is_valid_date(text: str) -> bool:
    """判断文本是否是合法的日期字符串。

    历史文件首行按约定是日期。一旦首行不是日期（例如文件被外部程序
    覆盖、写入中断导致首行变成记录内容），直接拿它拼文件名会在
    Windows 上抛出 WinError 123（文件名含非法字符），而这个异常发生在
    历史页初始化阶段，会让整个程序启动失败。
    """
    if not text or len(text) > 32:
        return False
    try:
        time.strptime(text, DATE_FORMAT)
    except (ValueError, TypeError):
        return False
    return True


def _get_archive_date():
    """获取用于归档历史的日期标识。

    优先用历史文件首行的日期；首行不是合法日期时，退回文件的修改时间，
    保证拿到的一定是可以安全用作文件名的日期字符串。
    """
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8', errors='replace') as f:
            first_line = f.readline().strip()
        if _is_valid_date(first_line):
            return first_line
    except OSError:
        pass

    try:
        return time.strftime(DATE_FORMAT, time.localtime(os.path.getmtime(HISTORY_FILE)))
    except OSError:
        return _get_today()


def _read_file(filepath):
    """读取历史文件，并按间隔符拆分为多条记录"""
    try:
        # errors='replace'：编码被外部程序破坏时也不要让历史页读崩启动流程
        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().split(SEPARATOR)
    except OSError:
        return ['']


def _repair_history_header():
    """修复首行不是日期的历史文件。

    历史文件首行约定是日期。现实中它可能不是：外部程序覆盖、写入中断、
    或者拷贝时把别的文件盖到了 history.txt 上。首行一旦是记录内容，
    move_history_file 会把它当日期去拼归档文件名，在 Windows 上拼出
    含冒号、反斜杠、斜杠的非法文件名并抛错，整个程序随之启动失败。

    这里直接把首行补成合法日期，已有记录一条不动。
    """
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
    except OSError:
        return

    first_line = content.split('\n', 1)[0].strip()
    if _is_valid_date(first_line):
        return

    # 补日期头后写回；文件为空时等同初始化
    repaired = _get_today() + '\n\n' + content
    try:
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            f.write(repaired)
        print('历史记录首行不是日期，已补充日期头修复')
    except OSError as error:
        print(f'历史记录修复失败：{error}')


def check_history_file():
    """检查历史文件和缓存目录是否存在"""
    if not os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            f.write(_get_today() + '\n' * 2)
    else:
        _repair_history_header()

    if not os.path.exists(HISTORY_CACHE):
        os.mkdir(HISTORY_CACHE)


def read_history_file(filename: str):
    """读取指定的历史文件；缓存中存在同名文件时优先读取缓存"""
    if not filename.endswith('.txt'):
        filename = filename + '.txt'

    cache_filepath = os.path.join(HISTORY_CACHE, filename)
    if os.path.exists(cache_filepath):
        return _read_file(cache_filepath)

    return _read_file(HISTORY_FILE)


def read_all_history():
    """读取当前历史文件和所有缓存历史文件"""
    histories = _read_file(HISTORY_FILE)

    try:
        filenames = os.listdir(HISTORY_CACHE)
    except OSError:
        return histories

    for filename in filenames:
        if filename.endswith('.txt'):
            cache_filepath = os.path.join(HISTORY_CACHE, filename)
            histories.extend(_read_file(cache_filepath))

    return histories


def move_history_file():
    """日期变化时，将旧记录移动到缓存目录"""
    if not os.path.exists(HISTORY_FILE):
        return

    # 首行不是合法日期时按文件修改时间归档，绝不用原始首行拼文件名：
    # 首行可能是整条记录（含 : \ / 等），在 Windows 上是非法文件名。
    history_date = _get_archive_date()
    if history_date == _get_today():
        return

    cache_filepath = os.path.join(HISTORY_CACHE, history_date + '.txt')
    try:
        shutil.move(HISTORY_FILE, os.path.normpath(cache_filepath))
    except OSError as error:
        # 归档失败不能让程序起不来：保留原文件，本次跳过归档
        print(f'历史记录归档失败，已跳过（{error}）')
        return
    check_history_file()


def _get_password_text(file_info: FileInfo, result_text: str):
    """获取写入历史记录的密码文本"""
    password = ''
    if result_text != Result7zip.Success.return_text:
        return password
    if not file_info.password:
        return password
    if file_info.password == FAKE_PASSWORD:
        return NO_PASSWORD_TEXT
    return file_info.password


def save_to_result(file_info: FileInfo):
    """保存文件信息类到本地"""
    filepath = file_info.filepath
    result_text = file_info.get_7zip_result().return_text
    password = _get_password_text(file_info, result_text)

    if file_info.extract_path:
        is_success_unzip = '是'
    else:
        is_success_unzip = '否'

    current_time = time.strftime(DATETIME_FORMAT, time.localtime())

    lines = [
        f'文件路径：{filepath}',
        f'处理结果：{result_text}',
        f'文件密码：{password}',
        f'是否完成解压：{is_success_unzip}',
        f'处理时间：{current_time}',
    ]
    info = '\n'.join(lines) + '\n' + SEPARATOR

    with open(HISTORY_FILE, 'a', encoding='utf-8') as f:
        f.write(info)


def search_cache(search_text: str):
    """搜索缓存对应的文本"""
    histories = read_all_history()

    matched_histories = []
    for history in histories:
        if search_text in history:
            matched_histories.append(history)

    return matched_histories
