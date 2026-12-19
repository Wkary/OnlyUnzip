"""临时解压文件夹的查找与删除。

并发解压时每个任务会使用带唯一后缀的临时文件夹
（UnzipTempFolder + 后缀），因此这里统一按「前缀」匹配，
避免任务异常中断后残留的临时目录被漏检。
"""

import os
from typing import Optional, Sequence, Union

import lzytools
import natsort

TEMP_EXTRACT_FOLDER = 'UnzipTempFolder'  # 临时解压文件夹名称（并发时会追加后缀）

PathInput = Union[str, Sequence[str]]
TempFolderResult = tuple[bool, Optional[str]]


def is_exists_temp_folder(paths: PathInput) -> TempFolderResult:
    """检查是否存在包含数据的临时解压文件夹，并返回第一个匹配的路径。"""
    for temp_folder in _create_temp_folder_paths(paths):
        if _is_non_empty_path(temp_folder):
            return True, temp_folder
    return False, None


def delete_temp_folder(paths: PathInput) -> None:
    """删除传入路径对应的临时解压文件夹（含并发任务产生的带后缀目录）。"""
    for temp_folder in _create_temp_folder_paths(paths):
        if os.path.exists(temp_folder):
            lzytools.file.delete(temp_folder, send_to_trash=False)


def _create_temp_folder_paths(paths: PathInput) -> list[str]:
    """生成去重且按自然顺序排序的临时解压文件夹路径。"""
    path_list = [paths] if isinstance(paths, str) else paths
    temp_folders = set()
    for path in path_list:
        parent_folder = os.path.dirname(path) if os.path.isfile(path) else path
        temp_folders.update(_find_temp_folders(parent_folder))
    return natsort.os_sorted(temp_folders)


def _find_temp_folders(parent_folder: str) -> list[str]:
    """列出父目录下所有以临时文件夹名为前缀的目录。

    包含两种形式：
    1. UnzipTempFolder            —— 单进程/默认
    2. UnzipTempFolder{后缀}      —— 并发解压时各任务的独立目录
    """
    found = []
    if not parent_folder or not os.path.isdir(parent_folder):
        return found

    # 精确匹配的默认目录
    default_folder = os.path.join(parent_folder, TEMP_EXTRACT_FOLDER)
    if os.path.exists(default_folder):
        found.append(default_folder)

    # 带后缀的并发目录
    try:
        for name in os.listdir(parent_folder):
            if not name.startswith(TEMP_EXTRACT_FOLDER):
                continue
            if name == TEMP_EXTRACT_FOLDER:
                continue
            full_path = os.path.join(parent_folder, name)
            if os.path.isdir(full_path):
                found.append(full_path)
    except OSError:
        pass
    return found


def _get_temp_folder_path(path: str) -> str:
    """获取文件所在目录或传入目录下的临时解压文件夹路径。"""
    parent_folder = os.path.dirname(path) if os.path.isfile(path) else path
    return os.path.join(parent_folder, TEMP_EXTRACT_FOLDER)


def _is_non_empty_path(path: str) -> bool:
    """判断路径是否存在且包含数据。"""
    return os.path.exists(path) and bool(lzytools.file.get_size(path))


# region 残留临时文件夹的分级处置
#
# 上一轮任务被中止（断电、结束进程、用户强停）后，临时文件夹里会留下
# 不完整的数据。此时若直接开新一轮解压，会有两个风险：
#   1) 旧数据混进新结果，用户拿到的是「半新半旧」的目录；
#   2) 新解压覆盖同名文件时，唯一可能还有价值的残留数据被抹掉。
# 因此解压前先判断残留数据的性质，再决定是清掉重来还是接着用。


def get_archive_extract_size(archive_path: str) -> int:
    """获取压缩包解压后的总字节数；拿不到返回 0"""
    if not archive_path or not os.path.isfile(archive_path):
        return 0
    # 延迟导入：function_7zip 反过来依赖本模块的常量，模块级导入会成环
    from common import function_7zip
    try:
        _, _, _, total_size = function_7zip.get_archive_test_target(archive_path)
    except Exception as error:
        print('读取压缩包解压后体积失败：', repr(error))
        return 0
    return max(0, int(total_size or 0))


def is_archive_available(archive_path: str) -> bool:
    """判断源压缩包当前是否仍然可用（存在且文件头能被 7z 读出来）"""
    if not archive_path or not os.path.isfile(archive_path):
        return False
    from common import function_7zip
    try:
        # l 指令只要能列出内容就说明包结构可读；解压密码错误不影响这个判断
        return bool(function_7zip.get_smallest_file_in_archive(archive_path))
    except Exception as error:
        print('检查压缩包可用性失败：', repr(error))
        return False


def inspect_temp_folder(temp_folder: str, archive_path: str = '') -> dict:
    """检查临时文件夹里的残留数据属于哪种情况

    返回字典：
        exists        —— 临时文件夹是否存在
        size          —— 残留数据的当前字节数
        expected      —— 压缩包解压后的应有字节数（拿不到为 0）
        is_complete   —— 残留数据是否已达到应有体积（可继续解压）
        has_archive   —— 源压缩包是否仍然可用
        model         —— 处置建议，见下方说明

    model 取值：
        'none'        —— 没有残留，正常解压
        'resume'      —— 残留完整且源包在，可接着用（7z 会覆盖同名文件）
        'discard'     —— 残留不完整/源包已不在/数据损坏，清掉重来
    """
    info = {
        'exists': False,
        'size': 0,
        'expected': 0,
        'is_complete': False,
        'has_archive': False,
        'model': 'none',
    }
    if not temp_folder or not os.path.isdir(temp_folder):
        return info

    info['exists'] = True
    try:
        info['size'] = int(lzytools.file.get_size(temp_folder) or 0)
    except Exception as error:
        print('统计临时文件夹体积失败：', repr(error))
        info['size'] = 0

    info['has_archive'] = is_archive_available(archive_path)
    info['expected'] = get_archive_extract_size(archive_path) if info['has_archive'] else 0

    # 体积达到应有量即认为残留可用。这里不做逐字节校验：
    # 校验要额外整包解一遍，而 7z 重新解压时本来就会覆盖同名文件，
    # 体积达标已经能排除「半截中断」这一最常见的情况。
    if info['expected'] > 0 and info['size'] >= info['expected'] * 0.999:
        info['is_complete'] = True

    if info['has_archive'] and info['is_complete']:
        info['model'] = 'resume'
    else:
        info['model'] = 'discard'
    return info


def clear_temp_folder(temp_folder: str) -> bool:
    """删除指定临时文件夹，返回是否成功清空"""
    if not temp_folder or not os.path.exists(temp_folder):
        return True
    try:
        lzytools.file.delete(temp_folder, send_to_trash=False)
        return True
    except Exception as error:
        print('清理临时文件夹失败：', repr(error))
        return False


def resolve_temp_folder(temp_folder: str, archive_path: str = '') -> tuple[str, dict]:
    """按分级策略处置残留临时文件夹，返回 (处置结果, 检查详情)

    处置结果：'none' / 'resume' / 'discard'。
    需要清理时本函数会实际删除残留目录，调用方据此决定是否继续解压。
    """
    info = inspect_temp_folder(temp_folder, archive_path)
    model = info['model']
    if model == 'discard':
        clear_temp_folder(temp_folder)
    if model != 'none':
        print(f'残留临时文件夹处置：{model}（残留 {info["size"]} / 应有 {info["expected"]}，'
              f'源包可用={info["has_archive"]}）')
    return model, info

# endregion
