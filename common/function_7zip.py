import os
import re
import subprocess
import tempfile
import threading

from common import function_queue, function_setting
from common.class_7zip import Result7zip
from common.function_extract import TEMP_EXTRACT_FOLDER

FAKE_PASSWORD = 'FAKEPASSWORD'
_process_running = None

# 并发解压时可能同时存在多个 7z 进程，必须全部记录，
# 否则「立即终止」只能杀掉最后一个，其余进程会继续写盘。
_process_running_set = set()
_process_set_lock = threading.Lock()


def register_process(process):
    """登记一个正在运行的 7z 进程"""
    with _process_set_lock:
        _process_running_set.add(process)


def unregister_process(process):
    """注销一个已结束的 7z 进程"""
    with _process_set_lock:
        _process_running_set.discard(process)


def get_running_processes():
    """获取所有仍在运行的 7z 进程（用于并发场景下的终止操作）"""
    with _process_set_lock:
        processes = list(_process_running_set)
    return [p for p in processes if p.poll() is None]


def _decode_7zip_output(data):
    """将7zip输出的字节数据解码为文本，兼容UTF-8/GBK并容忍无效字节。

    7zip的输出编码不固定，且可能混入无法用系统代码页解码的字节，
    直接让subprocess按文本模式解码会抛出UnicodeDecodeError。
    """
    if data is None:
        return ''
    if isinstance(data, str):
        return data
    if isinstance(data, (bytes, bytearray)):
        chunks = bytes(data).splitlines(keepends=True)
        decoded = []
        for chunk in chunks:
            try:
                decoded.append(chunk.decode('utf-8'))
            except UnicodeDecodeError:
                decoded.append(chunk.decode('gbk', errors='replace'))
        return ''.join(decoded)
    return str(data)


def get_7zip_path():
    """获取7zip路径"""
    path_setting = function_setting.get_7zip_path()
    if path_setting:
        return path_setting
    return r'./7-Zip/7z.exe'


def get_running_process():
    """获取正在运行的7zip进程，已结束则返回None"""
    print('当前运行线程', _process_running)
    if _process_running is not None and _process_running.poll() is None:
        return _process_running
    return None

def _get_password_part(password):
    """获取命令行中的密码参数。

    7zip 只支持 -p{Password} 这一种密码语法，并不存在 -y<文件 的读文件写法
    （-y 是不带参数的「全部回答是」开关，写成 -y<file 会报 Too long switch）。
    含空格或特殊字符的密码作为独立参数内联传递即可，不需要额外处理。
    """
    if not password:
        # 空密码时不传 -p，交给 7zip 按无密码处理，避免 -p 后为空触发密码询问
        return ''
    return '-p' + password


def _get_inside_path_part(inside_path):
    """获取命令行中指定内部文件的参数"""
    if inside_path:
        return inside_path
    return ''


def _build_check_command(mode, _7zip_path, file, password, inside_path):
    """构造l或t命令，返回参数列表。

    命令以参数列表形式直接交给 subprocess（不经由 shell），
    这样路径和密码中的空格、方括号、& | ^ % 等字符都不会被 shell 解释，
    既不需要加引号，也不会因为含空格被拆成多个参数。
    """
    command = [_7zip_path, mode, file]
    password_part = _get_password_part(password)
    if password_part:
        command.append(password_part)
    inside_path_part = _get_inside_path_part(inside_path)
    if inside_path_part:
        command.append(inside_path_part)
    return command


def _build_extract_command(_7zip_path, file, password, cover_model, output_folder, filter_rule):
    """构造x命令，返回参数列表（理由同 _build_check_command）"""
    command = [
        _7zip_path,
        'x',
        file,
        '-bsp1',
        '-bse1',
        '-bso1',
        cover_model,
    ]

    password_part = _get_password_part(password)
    if password_part:
        command.append(password_part)
    command.append('-o' + output_folder)

    if filter_rule:
        command.extend(filter_rule)

    return command


def _process_7zip_with_run(command):
    """使用run调用7zip，直接返回结果"""
    if isinstance(command, str):
        command = [command]

    print('调用7zip（run）：' + subprocess.list2cmdline(command))
    process = subprocess.run(command,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    process.stdout = _decode_7zip_output(process.stdout)
    process.stderr = _decode_7zip_output(process.stderr)
    print('返回码', process.returncode)
    print('错误信息', process.stderr)
    return process


def _get_error_type_from_text(output):
    """根据7zip输出文本识别错误类型"""
    if 'Wrong password' in output:
        return Result7zip.WrongPassword()
    if 'Missing volume' in output:
        return Result7zip.MissingVolume()
    if 'Cannot open the file as' in output:
        return Result7zip.WrongFiletype()
    return None


def _get_result_by_return_code(return_code):
    """根据返回码获取固定类型的结果，无法判断时返回None"""
    if return_code == 1:
        return Result7zip.Warning()
    if return_code == 7:
        return Result7zip.ErrorCommand()
    if return_code == 8:
        return Result7zip.NotEnoughMemory()
    if return_code == 255:
        return Result7zip.UserStopped()
    return None


def _analyse_process_return(process):
    """分析run调用7zip的返回结果"""
    return_code = process.returncode
    if return_code == 0:
        return Result7zip.Success()

    if return_code == 2:
        # process.stderr/stdout 已在 _process_7zip_with_run 中解码为文本，
        # 这里不能再用 str()，否则会得到 b'...' 形式的字节表示
        output = process.stderr + process.stdout
        error_type = _get_error_type_from_text(output)
        if error_type is not None:
            return error_type
        print('未知错误：' + output)
        return Result7zip.UnknownError(output or '未知错误')

    result = _get_result_by_return_code(return_code)
    if result is not None:
        return result
    return Result7zip.UnknownError('未知错误')


def _run_check_command(mode, _7zip_path, file, password, inside_path):
    """执行l或t命令并分析结果"""
    command = _build_check_command(mode, _7zip_path, file, password, inside_path)
    process = _process_7zip_with_run(command)
    result = _analyse_process_return(process)

    if isinstance(result, Result7zip.Success):
        result.password = password

    return result


def process_7zip_l(_7zip_path, file, password, inside_path=''):
    """使用l命令测试指定文件的密码"""
    return _run_check_command('l', _7zip_path, file, password, inside_path)


def process_7zip_t(_7zip_path, file, password, inside_path=''):
    """使用t命令测试指定文件的密码"""
    return _run_check_command('t', _7zip_path, file, password, inside_path)


def _get_extract_error_type(output):
    """分析解压输出中的错误事件。

    返回三个值：错误类型、是否停止读取输出、是否为虚假成功。
    """
    if re.search('Wrong password', output):
        return Result7zip.WrongPassword(), True, False
    if re.search('Missing volume', output):
        return Result7zip.MissingVolume(), True, False
    if re.search('Cannot open the file as', output):
        return Result7zip.WrongFiletype(), False, False
    if re.search('No files to process', output):
        # 解压过滤规则把包内文件全部排除时，7zip 返回码仍是 0，
        # 只是输出 No files to process，这里单独识别，避免误报为未知错误
        return Result7zip.AllFilesFiltered(), True, True
    return None, False, False


def _read_process_line(process):
    """读取7zip输出的一行，兼容回车、换行和回车换行三种分隔符。

    7zip 用回车符原地刷新进度行，二进制管道按 readline()
    只会按换行符切分，进度会一直积在缓冲区里直到进程结束。
    这里逐字节读取并自行识别分隔符，保证进度可以实时送到界面。
    """
    data = bytearray()
    while True:
        char = process.stdout.read(1)
        if not char:
            return _decode_7zip_output(bytes(data))
        if char in (b'\r', b'\n'):
            if not data and char == b'\n':
                continue
            return _decode_7zip_output(bytes(data))
        data.extend(char)


def _send_progress(queue_sender, output):
    """从输出文本中提取进度并发送"""
    match_progress = re.search(r'(\d{1,3})% *\d*', output)
    if not match_progress:
        return

    current_progress = int(match_progress.group(1))
    if current_progress:
        queue_sender.send_data(current_progress)


def _start_stderr_reader(process):
    """在后台线程中读取 7zip 的 stderr。

    主循环只读 stdout，若 stderr 也接了管道却没人读，
    一旦 7zip 往 stderr 写得够多，管道缓冲区写满后它就会阻塞，
    整个解压会卡住不动。因此这里单独开线程把 stderr 抽干并留存。
    """
    holder = {'text': ''}

    def _reader():
        try:
            data = process.stderr.read()
        except Exception:
            return
        holder['text'] = _decode_7zip_output(data)

    thread = threading.Thread(target=_reader, daemon=True)
    thread.start()
    holder['thread'] = thread
    return holder


def _finish_stderr_reader(process, holder):
    """等待 stderr 读取线程结束并返回其内容"""
    if not holder:
        return ''
    thread = holder.get('thread')
    if thread is not None:
        thread.join(timeout=2)
    text = holder.get('text') or ''
    if text.strip():
        print('7zip错误输出：\n' + text.strip())
    return text


def _read_extract_output(process, queue_sender):
    """实时读取解压输出，提取错误类型和进度"""
    stderr_holder = _start_stderr_reader(process)
    error_type = None
    last_output = ''
    is_fake_success = False
    is_read_stderr = True
    is_read_progress = True

    while True:
        output = _read_process_line(process)
        last_output = output

        if output.strip():
            print('7zip实时输出文本：\n' + output.strip())

        if output == '' and process.poll() is not None:
            break

        if is_read_stderr and output.strip():
            found_error_type, should_stop, found_fake_success = _get_extract_error_type(output)
            if found_error_type is not None:
                error_type = found_error_type
            if found_fake_success:
                is_fake_success = True
            if should_stop:
                is_read_stderr = False
                is_read_progress = False

        if is_read_progress and output:
            _send_progress(queue_sender, output)

    # 解压失败时 7zip 有时只把原因写进 stderr，这里补读一次作为兜底
    stderr_text = _finish_stderr_reader(process, stderr_holder)
    if stderr_text and not last_output:
        last_output = stderr_text

    return error_type, is_fake_success, last_output


def _get_extract_result(return_code, error_type, output, password, is_fake_success):
    """根据解压结果生成结果对象"""
    if return_code == 0:
        if is_fake_success and error_type is not None:
            return error_type
        return Result7zip.Success(password)

    if return_code == 2:
        if error_type is not None:
            return error_type
        return Result7zip.UnknownError(output)

    result = _get_result_by_return_code(return_code)
    if result is not None:
        return result
    return Result7zip.UnknownError('未知错误')


def process_7zip_x(_7zip_path, file, password, cover_model, output_folder, filter_rule=None,
                   queue_sender=None):
    """解压指定文件，并实时发送解压进度

    :param queue_sender: 进度接收器。并发解压时由各任务自带，
                         不传则使用全局共享的接收器。
    """
    if queue_sender is None:
        queue_sender = function_queue.get_sender()
    command = _build_extract_command(_7zip_path, file, password, cover_model, output_folder, filter_rule)

    print('调用7zip（Popen）：' + subprocess.list2cmdline(command))
    process = subprocess.Popen(command,
                               stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,
                               creationflags=subprocess.CREATE_NO_WINDOW)

    global _process_running
    _process_running = process
    register_process(process)

    try:
        error_type, is_fake_success, last_output = _read_extract_output(process, queue_sender)

        print('识别的错误类型', error_type)
        return_code = process.poll()
        return _get_extract_result(return_code, error_type, last_output, password, is_fake_success)
    finally:
        # 无论成功、失败还是异常，都要从运行集合中移除，避免终止操作误杀已结束进程
        unregister_process(process)


def get_temp_dirpath(dirpath, suffix=''):
    """获取根据传入路径计算的临时文件夹路径

    :param suffix: 并发解压时为每个任务附加的唯一后缀，避免多个任务
                   写入同一个临时文件夹导致解压结果相互污染。
    """
    folder_name = TEMP_EXTRACT_FOLDER if not suffix else f'{TEMP_EXTRACT_FOLDER}{suffix}'
    return os.path.normpath(os.path.join(dirpath, folder_name))


def get_system_temp_root():
    """返回系统临时目录的根路径（通常位于系统盘）"""
    return tempfile.gettempdir()


def get_temp_work_dirpath(base_dirpath, archive_path, suffix=''):
    """计算解压使用的临时工作目录。

    普通模式下临时目录位于目标输出目录内（与压缩包同盘），移动成品时
    只是同盘改名，开销极小。

    临时文件模式下临时目录位于 base_dirpath（快盘，通常是系统临时目录），
    每个压缩包再按「盘符 + 文件名」做唯一子目录，避免不同盘的同名压缩包
    相互覆盖。解压完成后成品要从快盘移动到慢盘，这一步由调用方负责。

    :param base_dirpath: 临时文件模式的根目录
    :param archive_path: 当前处理的压缩包路径，用于生成唯一子目录名
    :param suffix: 并发后缀
    """
    # 用压缩包所在盘的盘符加文件名做命名，保证跨盘的相同文件名也不冲突
    drive = os.path.splitdrive(os.path.abspath(archive_path))[0].replace(':', '')
    title = os.path.splitext(os.path.basename(archive_path))[0]
    # 文件名里可能有 Windows 不允许的字符，统一替换掉
    safe_title = ''.join('_' if ch in '<>:"/\\|?*' else ch for ch in title)
    folder_name = f'{drive}_{safe_title}' if drive else safe_title
    if suffix:
        folder_name = f'{folder_name}{suffix}'
    return os.path.normpath(os.path.join(base_dirpath, folder_name))


def list_temp_work_dirpaths(base_dirpath, archive_path):
    """列出该压缩包在临时根目录下遗留的全部临时子目录。

    并发时每个任务的临时目录会带唯一后缀（_1/_2/_3），后缀由调度顺序决定，
    同一个包这次用 _1、下次可能用 _3。中断后这些目录会永久留在快盘上，
    因此清理时必须按前缀把所有后缀目录一并找出来，而不是只清本次用到的那个。
    """
    if not base_dirpath or not os.path.isdir(base_dirpath):
        return []
    prefix = os.path.basename(get_temp_work_dirpath(base_dirpath, archive_path))
    found = []
    try:
        for name in os.listdir(base_dirpath):
            # 并发后缀固定是「_数字」。只认这种形式，避免把别的包一起误删，
            # 例如 pkg0 不能连 pkg01、pkg0_备份 这些无关目录也删掉。
            suffix = name[len(prefix):] if name.startswith(prefix) else None
            if suffix is None:
                continue
            if suffix and not (suffix.startswith('_') and suffix[1:].isdigit()):
                continue
            path = os.path.join(base_dirpath, name)
            if os.path.isdir(path):
                found.append(path)
    except OSError as error:
        print('列举临时目录失败：', repr(error))
    return found


def progress_7zip_x_with_temp_folder(_7zip_path, file, password, cover_model, output_folder,
                                     filter_rule=None, temp_suffix='', queue_sender=None):
    """解压指定文件到临时文件夹，并实时发送解压进度"""
    extract_dirpath_temp = get_temp_dirpath(output_folder, temp_suffix)
    return process_7zip_x(_7zip_path, file, password, cover_model, extract_dirpath_temp, filter_rule,
                          queue_sender=queue_sender)


def _find_first_line_index(lines, prefix):
    """查找第一行以指定文本开头的行号"""
    for index, line in enumerate(lines):
        if line.startswith(prefix):
            return index
    return None


def _find_last_line_index(lines, prefix):
    """查找最后一行以指定文本开头的行号"""
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith(prefix):
            return index
    return None


def _read_process_stdout_get_files(process):
    """从run结果的stdout中提取文件类型和内部文件路径"""
    files_dict: dict = {'filetype': None, 'paths': None}
    stdout = process.stdout
    if not stdout:
        return files_dict

    lines = stdout.splitlines()

    type_index = _find_first_line_index(lines, 'Type = ')
    if type_index is not None:
        files_dict['filetype'] = lines[type_index][len('Type = '):]

    start_index = _find_last_line_index(lines, '   Date')
    end_index = _find_last_line_index(lines, '----------')
    if start_index is None or end_index is None or end_index <= start_index:
        return files_dict

    name_index = lines[start_index].find('Name')
    if name_index < 0:
        return files_dict

    paths = []
    for line in lines[start_index + 2:end_index]:
        if 'D....' not in line:
            paths.append(line[name_index:])
    files_dict['paths'] = paths

    return files_dict


def _run_7zip_list(archive_path):
    """使用l命令获取压缩包列表信息"""
    command = [get_7zip_path(), 'l', archive_path, '-p' + FAKE_PASSWORD]
    process = subprocess.run(command,
                             stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    process.stdout = _decode_7zip_output(process.stdout)
    process.stderr = _decode_7zip_output(process.stderr)
    return process


def _find_list_boundaries(lines):
    """查找压缩包列表信息中表头和表尾的位置"""
    title_index = None
    end_index = None

    for index, line in enumerate(lines):
        if line.startswith('--------'):
            title_index = index - 1
            break

    for index in range(len(lines) - 1, -1, -1):
        if lines[index].startswith('--------'):
            end_index = index + 1
            break

    return title_index, end_index


def _get_list_columns(line):
    """根据分隔线计算各列的起止位置"""
    columns = []
    start = 0

    for _ in range(4):
        end = line.find(' -', start)
        if end < 0:
            return None
        columns.append((start, end))
        start = end + 1

    columns.append((start, start + 200))
    return columns


def _parse_file_lines(lines, columns):
    """解析压缩包列表中的文件信息"""
    date_range = columns[0]
    attr_range = columns[1]
    size_range = columns[2]
    compressed_range = columns[3]
    name_range = columns[4]

    infos = []
    for line in lines:
        data = line[date_range[0]:date_range[1]].strip()
        attr = line[attr_range[0]:attr_range[1]].strip()
        size_text = line[size_range[0]:size_range[1]].strip()
        compressed_text = line[compressed_range[0]:compressed_range[1]].strip()
        name = line[name_range[0]:name_range[1]].strip()

        if not size_text.isdigit() or not compressed_text.isdigit():
            continue

        info = {
            'data': data,
            'attr': attr,
            'size': int(size_text),
            'compressed': int(compressed_text),
            'name': name
        }
        infos.append(info)

    return infos


def get_smallest_file_in_archive(archive_path):
    """获取压缩文件中最小的文件内部路径"""
    print('提取压缩文件内部文件路径')
    result = _run_7zip_list(archive_path)
    return _parse_smallest_file(result.stdout)


def _parse_smallest_file(stdout):
    """从 l 指令的输出里解析出最小的文件内部路径"""
    smallest_file, _, _ = _parse_smallest_and_total(stdout)
    return smallest_file


def get_archive_test_target(archive_path):
    """获取「用于快速校验的内部文件」与固实标志

    返回 (smallest_file, is_solid, smallest_size, total_size)：
        smallest_file —— 包内最小文件路径；文件头加密或解析失败时为 None；
        is_solid      —— 是否为固实压缩包；拿不到列表信息时为 None；
        smallest_size —— 包内最小文件的字节数；拿不到时为 0；
        total_size    —— 包内文件解压后总字节数；拿不到时为 0。

    固实包里所有文件同属一个压缩块，只校验一个文件仍要从块首解压，
    实测并不比校验全量便宜（60MB：全量 116ms / 单文件 124ms）；
    非固实包则可以只解压那一个文件（60MB：全量 113ms / 单文件 72ms）。
    调用方据此决定是否值得改用内部路径。
    """
    print('提取压缩文件内部文件路径')
    result = _run_7zip_list(archive_path)
    stdout = result.stdout

    is_solid = None
    for line in stdout.split('\n'):
        # 列表信息里固实标记形如「Solid = +」或「Solid = -」
        if line.startswith('Solid ='):
            is_solid = line.split('=', 1)[1].strip() == '+'
            break

    smallest_file, smallest_size, total_size = _parse_smallest_and_total(stdout)
    return smallest_file, is_solid, smallest_size, total_size


def _parse_smallest_and_total(stdout):
    """从 l 输出解析最小文件名与全部文件解压后总大小"""
    if '--------' not in stdout:
        return None, 0, 0

    print(stdout)
    lines = stdout.split('\n')
    title_index, end_index = _find_list_boundaries(lines)
    if title_index is None or title_index < 0:
        return None, 0, 0
    if end_index is None or end_index <= title_index + 1:
        return None, 0, 0

    lines_info = lines[title_index:end_index]
    columns = _get_list_columns(lines_info[1])
    if columns is None:
        return None, 0, 0

    infos = _parse_file_lines(lines_info, columns)

    smallest_file = ''
    smallest_size = None
    total_size = 0
    for info in infos:
        if info['attr'] == 'D....':
            continue
        total_size += info['size']
        if smallest_size is None or info['size'] < smallest_size:
            smallest_file = info['name']
            smallest_size = info['size']

    return smallest_file, smallest_size or 0, total_size
