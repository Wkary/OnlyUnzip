import os
import re

import lzytools_archive

# 从文件名中提取密码的规则，按原有顺序排列
PASSWORD_PATTERNS: list[str] = [
    r'#(.*?)\s',  # #xxx 格式
    r'@(.*?)\s',  # @xxx 格式
    r'【(.*?)】',  # 【xxx】格式
    r'\[(.*?)\]',  # [xxx] 格式
    r'\((.*?)\)',  # (xxx) 格式
    r'密码[:：]?\s*(\S+)\s',  # 密码xxx、密码:xxx、密码：xxx 格式
    r'解压码[:：]?\s*(\S+)\s',  # 解压码xxx、解压码:xxx、解压码：xxx 格式
    r'解压密码[:：]?\s*(\S+)\s',  # 解压密码xxx、解压密码:xxx、解压密码：xxx 格式
    r'pw[:：]?\s*(\S+)\s',  # pwxxx、pw:xxx、pw：xxx 格式
    r'PW[:：]?\s*(\S+)\s',  # PWxxx、PW:xxx、PW：xxx 格式
]


def read_password_from_filename(filetitle: str) -> set[str]:
    """从文件名中读取可能包含的密码

    :param filetitle: str，不含后缀的文件名
    :return: 提取到的密码集合
    """
    pws: set[str] = set()

    # 提取以空格分隔的首尾文本
    parts = filetitle.split(' ')
    pws.add(parts[0])
    pws.add(parts[-1])

    # 按规则逐项提取
    for pattern in PASSWORD_PATTERNS:
        pws.update(re.findall(pattern, filetitle))

    return pws


def get_filetitle(filename: str) -> str:
    """剔除文件名中的压缩文件扩展名。

    lzytools_archive>=0.1.0 的 get_filetitle 只在命中分卷规则时才剥掉后缀，
    而 .7z / .rar / .tar 等常规单文件压缩包没有对应的分卷规则，会原样返回
    带后缀的文件名（0.0.3 则是非分卷时走 splitext，行为正常）。
    这里补一层兜底，保持与 2.2.1 一致的结果。

    :param filename: 文件名（可包含路径，可包含文件扩展名）
    :return: 剔除压缩文件扩展名后的文件标题
    """
    filetitle = lzytools_archive.get_filetitle(filename)
    if filetitle != os.path.basename(filename):
        # 命中了分卷规则，lzytools_archive 已经剥掉分卷标记
        return filetitle

    # 未命中任何分卷规则：按最后一个扩展名剥离。
    # 这里对原始 filename 做 splitext，保留路径部分，与 0.0.3 的语义一致
    return os.path.splitext(filename)[0]
