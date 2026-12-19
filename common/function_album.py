"""图册文件夹识别与规范化。

有些资源站的图册压缩包解开后，文件夹名形如：

    Tomoyo酱 - NO.001 碧蓝航线-黛朵 [20P 43.1MB]
    阿包也是兔娘 NO.001 芙兰朵露 [23P 27.2MB]

名称里的「NO.001」是作品序号、「[20P 43.1MB]」是图片数量与体积，都属于
发布方的标记而非作品名。本模块负责把它规范成「作者-标题」，
并把文件夹内的图片按顺序重命名为「作品名_序号」，保证排序稳定。

序号位数 = 总数量的位数 + 1：
    20  张 -> 3 位 -> 001 ~ 020
    200 张 -> 4 位 -> 0001 ~ 0200
多出的一位用于容纳页码超过总量的情况，也让排序在任何数量下都不会乱。
"""

from __future__ import annotations

import os
import re

# 图片扩展名白名单（含大写形式，Windows 不区分大小写但要保留原名）
IMAGE_EXTENSIONS = {
    '.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp', '.tif', '.tiff', '.avif',
}

# 尾部的「[20P 43.1MB]」数量/体积标记
TAIL_SIZE_RE = re.compile(
    r'\s*\[\s*\d+\s*P\s+[\d.]+\s*[KMG]?\s*B\s*\]\s*$', re.IGNORECASE)

# 「作者 - NO.001 标题」，作者与序号之间带连字符
NUM_WITH_DASH_RE = re.compile(r'\s*[-~—]\s*NO\.?\s*\d+\s+', re.IGNORECASE)

# 「作者 NO.001 标题」，作者与序号之间只有空格
NUM_PLAIN_RE = re.compile(r'\s*NO\.?\s*\d+\s+', re.IGNORECASE)

# 文件名里不能出现的字符（Windows）
ILLEGAL_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# 判定为「图册文件夹」的最少图片数
MIN_ALBUM_IMAGES = 2


def is_image_file(filename: str) -> bool:
    """判断是否为图片文件（按扩展名）"""
    return os.path.splitext(filename)[1].lower() in IMAGE_EXTENSIONS


def get_image_files(dirpath: str) -> list[str]:
    """返回文件夹内一级的图片文件名（已排序）"""
    try:
        names = os.listdir(dirpath)
    except OSError:
        return []
    files = [n for n in names
             if is_image_file(n) and os.path.isfile(os.path.join(dirpath, n))]
    return sorted(files)


def is_album_folder(dirpath: str) -> bool:
    """判断文件夹是否为「图册」：一级子项只有图片，且数量达到下限。

    判定标准刻意保守——只要目录里还有子文件夹、或混有非图片文件，
    就直接判定不是图册，避免误改正常的解压结果目录。
    """
    if not os.path.isdir(dirpath):
        return False
    try:
        entries = os.listdir(dirpath)
    except OSError:
        return False

    for name in entries:
        full = os.path.join(dirpath, name)
        if os.path.isdir(full):
            return False
        if not is_image_file(name):
            return False
    return len(entries) >= MIN_ALBUM_IMAGES


def parse_album_name(folder_name: str) -> str:
    """把图册文件夹名规范化为「作者-标题」。

    去尾部数量/体积标记 -> 去作品序号 -> 去尾部空格。
    识别不到序号段时原样返回（只做尾部标记清理）。
    """
    name = folder_name.strip()
    name = TAIL_SIZE_RE.sub('', name)

    # 带连字符的写法优先，保持作者与标题之间用「-」连接
    if NUM_WITH_DASH_RE.search(name):
        name = NUM_WITH_DASH_RE.sub('-', name)
    elif NUM_PLAIN_RE.search(name):
        name = NUM_PLAIN_RE.sub(' ', name)

    return name.strip()


def sanitize_filename(name: str) -> str:
    """去掉文件名中的非法字符与首尾空白/点"""
    name = ILLEGAL_CHARS_RE.sub('_', name)
    return name.strip().rstrip('.')


def sequence_width(total: int) -> int:
    """返回序号位数：总数量的十进制位数 + 1"""
    return len(str(max(total, 1))) + 1


def build_image_name(base: str, index: int, width: int, ext: str) -> str:
    """拼装单张图片的新文件名，如「作品名_001.jpg」"""
    return f'{base}_{str(index).zfill(width)}{ext}'


def _natural_key(filename: str):
    """按文件名中的数字排序，避免 Picture_10 排在 Picture_2 前面"""
    parts = re.split(r'(\d+)', filename)
    return [int(p) if p.isdigit() else p.lower() for p in parts]


def _unique_target(dirpath: str, filename: str, taken: set) -> str:
    """生成不冲突的目标文件名；冲突时追加 _1、_2 递避"""
    stem, ext = os.path.splitext(filename)
    candidate = filename
    counter = 1
    while candidate.lower() in taken or os.path.exists(os.path.join(dirpath, candidate)):
        candidate = f'{stem}_{counter}{ext}'
        counter += 1
    taken.add(candidate.lower())
    return candidate


def rename_album_images(dirpath: str, base_name: str = None) -> dict:
    """把图册文件夹内的图片按顺序重命名，并可选地重命名文件夹本身。

    :param dirpath: 图册文件夹路径
    :param base_name: 用作文件前缀的名称；为空时从文件夹名解析
    :return: {'folder': 最终文件夹路径, 'renamed': 改名数量, 'base': 前缀名}
    """
    result = {'folder': dirpath, 'renamed': 0, 'base': ''}
    folder_name = os.path.basename(os.path.normpath(dirpath))

    base = sanitize_filename(base_name or parse_album_name(folder_name))
    if not base:
        base = sanitize_filename(folder_name)
    result['base'] = base

    images = get_image_files(dirpath)
    if not images:
        return result

    images.sort(key=_natural_key)
    total = len(images)
    width = sequence_width(total)

    # 第一阶段：全部改成不会撞名的临时名，避免「001.jpg -> 002.jpg」这类
    # 顺序交错时的互相覆盖（A 的目标名恰好是尚未处理的 B 的原名）。
    staged = []
    for order, origin in enumerate(images, start=1):
        ext = os.path.splitext(origin)[1]
        temp_name = f'__album_tmp_{order:06d}{ext}'
        try:
            os.rename(os.path.join(dirpath, origin),
                      os.path.join(dirpath, temp_name))
        except OSError as error:
            print(f'图册改名暂存失败，跳过该文件：{origin}（{error}）')
            continue
        staged.append((order, temp_name, ext))

    # 第二阶段：改成最终名称，冲突时追加 _1、_2 递避
    taken = set()
    renamed = 0
    for order, temp_name, ext in staged:
        target = build_image_name(base, order, width, ext)
        target = _unique_target(dirpath, target, taken)
        try:
            os.rename(os.path.join(dirpath, temp_name),
                      os.path.join(dirpath, target))
            renamed += 1
        except OSError as error:
            print(f'图册改名失败：{temp_name} -> {target}（{error}）')
            # 尽量还原为暂存名之外的可用名称，避免丢文件
            try:
                os.rename(os.path.join(dirpath, temp_name),
                          os.path.join(dirpath, f'{base}_{order}{ext}'))
            except OSError:
                pass

    result['renamed'] = renamed
    return result


def normalize_album_folder(dirpath: str, rename_folder: bool = True) -> dict:
    """识别图册文件夹并规范化：重命名文件夹 + 重排内部图片。

    不是图册时原样返回，绝不修改任何东西。

    :param dirpath: 待检查的文件夹路径
    :param rename_folder: 是否连文件夹一起重命名
    :return: {'folder': 最终路径, 'renamed': 改名图片数, 'base': 前缀名,
              'is_album': 是否判定为图册}
    """
    result = {'folder': dirpath, 'renamed': 0, 'base': '', 'is_album': False}
    if not os.path.isdir(dirpath):
        return result
    if not is_album_folder(dirpath):
        return result

    result['is_album'] = True
    folder_name = os.path.basename(os.path.normpath(dirpath))
    base = sanitize_filename(parse_album_name(folder_name))
    if not base:
        base = sanitize_filename(folder_name)
    result['base'] = base

    renamed_info = rename_album_images(dirpath, base)
    result['renamed'] = renamed_info['renamed']

    if not rename_folder:
        return result

    # 文件夹名已经是规范形式时不重复改名
    current = os.path.basename(os.path.normpath(dirpath))
    if current == base:
        result['folder'] = dirpath
        return result

    parent = os.path.dirname(os.path.normpath(dirpath))
    target_path = _unique_dir_target(parent, base)
    try:
        os.rename(dirpath, target_path)
        result['folder'] = target_path
    except OSError as error:
        print(f'图册文件夹重命名失败，保留原名：{dirpath}（{error}）')
        result['folder'] = dirpath
    return result


def _unique_dir_target(parent: str, dirname_: str) -> str:
    """返回父目录下不冲突的文件夹路径"""
    candidate = os.path.join(parent, dirname_)
    if not os.path.exists(candidate):
        return candidate
    counter = 1
    while True:
        candidate = os.path.join(parent, f'{dirname_} ({counter})')
        if not os.path.exists(candidate):
            return candidate
        counter += 1
