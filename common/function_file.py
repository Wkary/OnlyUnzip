import os
import shutil
from typing import Dict, List, Union

import lzytools


def move_file_to_folder(
        files_need_move: Union[str, List[str]],
        target_dirpath: str
) -> Dict[str, str]:
    """移动文件/文件夹到目标目录。

    :param files_need_move: 需要移动的路径，支持单个路径或路径列表
    :param target_dirpath: 目标文件夹路径
    :return: 原路径到新路径的映射
    """
    # 统一处理单个路径和路径列表
    if isinstance(files_need_move, str):
        files_need_move = [files_need_move]

    target_dirpath = os.path.normpath(target_dirpath)
    moved_files: Dict[str, str] = {}
    for file in files_need_move:
        file = os.path.normpath(file)

        # 源路径已不存在：上一次移动已经把这条路径消耗掉了
        if not os.path.exists(file):
            continue

        # 已经直属于目标目录：再移动一次只会被改名成 xxx (1)，属于无意义操作
        if os.path.normpath(os.path.dirname(file)) == target_dirpath:
            continue

        # 目标目录位于待移动路径内部时跳过，避免把父目录移动到自身内部
        if lzytools.file.is_subpath(file, target_dirpath):
            continue

        filename = os.path.basename(file)
        no_dup_name = _get_no_duplicate_name(file, filename, target_dirpath)
        new_filepath = os.path.normpath(os.path.join(target_dirpath, no_dup_name))

        shutil.move(file, new_filepath)
        moved_files[file] = new_filepath

    return moved_files


def _get_no_duplicate_name(file: str, filename: str, target_dirpath: str) -> str:
    """返回目标目录中不重名的文件/文件夹名称。"""
    if not lzytools.file.is_dup_filename(filename, target_dirpath):
        return filename

    # 文件夹名称可能包含“.”，按整体处理，避免被误判为文件后缀
    if os.path.isdir(file):
        return lzytools.file.create_nodup_filename_standard_digital_suffix(
            filetitle=filename,
            check_dirpath=target_dirpath
        )

    filetitle, file_extension = os.path.splitext(filename)
    return lzytools.file.create_nodup_filename_standard_digital_suffix(
        filetitle=filetitle,
        check_dirpath=target_dirpath,
        filename_extension=file_extension
    )


def remove_empty_folder_bottom_up(dirpath: str, include_self: bool = False) -> List[str]:
    """自底向上删除 dirpath 之下的空文件夹。

    不使用 lzytools.file.delete_empty_folder，原因有二：
      1) lzytools<=0.1.12 对已经不存在的路径会抛 FileNotFoundError；
      2) 它内部用 natsort 排序，父目录可能排在子目录之前，导致
         os.rmdir(非空目录) 抛 OSError [WinError 145]。
    本实现用 os.walk(topdown=False) 保证子目录先于父目录处理，
    并对每次 rmdir 单独 try/except，任何一步失败都不影响其余步骤。

    :param dirpath: 起始文件夹路径
    :param include_self: 为 True 时连同 dirpath 自身一起删除
    :return: 已删除的路径列表
    """
    if not os.path.isdir(dirpath):
        return []

    target_dirpath = os.path.normpath(dirpath)
    deleted: List[str] = []
    for current_dirpath, _dirnames, _filenames in os.walk(target_dirpath, topdown=False):
        current_dirpath = os.path.normpath(current_dirpath)
        if current_dirpath == target_dirpath and not include_self:
            continue
        try:
            if os.listdir(current_dirpath):
                continue
            os.rmdir(current_dirpath)
            deleted.append(current_dirpath)
        except OSError:
            # 目录非空 / 被占用 / 已被上层递归删掉，均直接跳过
            continue
    return deleted


def break_folder_bottom(dirpath: str) -> str:
    """解散文件夹：将最底层首个非空文件夹移到顶层目录之外。

    :param dirpath: 需要解散的顶层文件夹路径
    :return: 移动后的路径；无需移动时返回原路径
    """
    if not os.path.isdir(dirpath):
        return dirpath

    top_dirpath = os.path.normpath(dirpath)
    deepest_file = os.path.normpath(lzytools.file.get_first_multi_file_dirpath(dirpath))

    # 最深一级就是顶层目录本身，无需移动
    if deepest_file == top_dirpath:
        return dirpath

    parent_dirpath = os.path.dirname(top_dirpath)
    moved_files = move_file_to_folder(deepest_file, parent_dirpath)

    # 内容已移出，顶层目录此时应为空，连同自身一并删除。
    # 必须用 rmdir；os.remove 对目录会抛 PermissionError [WinError 5]
    remove_empty_folder_bottom_up(top_dirpath, include_self=True)

    # 没有产生移动（例如 deepest_file 本来就直属于 parent_dirpath）时返回原路径
    if not moved_files:
        return dirpath
    return list(moved_files.values())[0]


def break_folder_top(dirpath: str) -> str:
    """解散文件夹：将最底层首个非空文件夹下的内容移到顶层目录。

    :param dirpath: 需要解散的顶层文件夹路径
    :return: 顶层文件夹路径
    """
    if not os.path.isdir(dirpath):
        return dirpath

    top_dirpath = os.path.normpath(dirpath)
    deepest_file = os.path.normpath(lzytools.file.get_first_multi_file_dirpath(dirpath))

    # 已在顶层目录本身 / 已直属于顶层目录：无需移动
    if deepest_file == top_dirpath:
        return dirpath

    move_file_to_folder(deepest_file, dirpath)

    # 关键修复：上面的移动已经让 deepest_file 这条路径失效，
    # 必须改用仍然有效的顶层目录 dirpath 来清理空壳。
    # 顶层目录本身始终保留（解散的是它的下级，不是它自己）。
    remove_empty_folder_bottom_up(top_dirpath, include_self=False)

    return dirpath


def break_folder_files(dirpath: str) -> str:
    """解散文件夹：将所有文件移到顶层目录下，并删除空的子文件夹。

    :param dirpath: 需要解散的顶层文件夹路径
    :return: 顶层文件夹路径
    """
    if not os.path.isdir(dirpath):
        return dirpath

    top_dirpath = os.path.normpath(dirpath)
    files = lzytools.file.get_files_in_dir(dirpath)

    # move_file_to_folder 内部已逐个跳过「不存在」与「已在目标目录中」的路径
    move_file_to_folder(list(files), dirpath)

    remove_empty_folder_bottom_up(top_dirpath, include_self=False)

    return dirpath
