"""OnlyUnzip 程序入口：解析命令行参数并启动界面。"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from typing import cast

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from common.hang_watchdog import HangWatchdog
from components import window
from components.page_about.viewer import VERSION

APP_NAME = 'OnlyUnzip'
APP_TITLE = f'{APP_NAME} {VERSION}'


def parse_cmd_paths(argv: Sequence[str] | None = None) -> list[str]:
    """把命令行参数解析为绝对路径；相对路径基于启动时的 cwd。"""
    args = list(sys.argv[1:] if argv is None else argv)
    cwd = os.getcwd()  # 必须在切换工作目录前取值
    return [os.path.normpath(os.path.join(cwd, arg)) for arg in args]


def set_working_directory_to_exe_path() -> None:
    """切换工作目录到程序所在目录，避免拖入/命令行启动时资源路径出错。"""
    exe_path = os.path.abspath(sys.argv[0] or sys.executable)
    exe_dir = os.path.dirname(exe_path)
    if exe_dir:
        os.chdir(exe_dir)


def load_app(paths: Sequence[str] | None = None) -> None:
    """创建界面并进入事件循环。"""
    app = cast(QApplication, QApplication.instance() or QApplication([]))
    app.setStyle('Fusion')
    app.setFont(QFont('Microsoft YaHei', 10))

    presenter = window.get_presenter()
    presenter.set_default_app_title(APP_TITLE)
    presenter.viewer.show()

    # 卡死自诊断：主线程长时间无响应时把各线程调用栈写到程序目录，
    # 便于定位「解压中途白屏」这类现场已经消失的问题。
    watchdog = HangWatchdog()
    heartbeat = QTimer()
    heartbeat.setInterval(500)
    heartbeat.timeout.connect(watchdog.beat)
    heartbeat.start()
    watchdog.start()

    if paths:
        presenter.accept_paths_from_cmd(list(paths))
    app.exec()


def main(argv: Sequence[str] | None = None) -> int:
    """解析参数 -> 切换工作目录 -> 启动界面。"""
    paths = parse_cmd_paths(argv)
    set_working_directory_to_exe_path()

    load_app(paths)
    return 0


if __name__ == '__main__':
    sys.exit(main())
