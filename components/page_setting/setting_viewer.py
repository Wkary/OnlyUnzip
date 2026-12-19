# 设置模块的界面组件
# 只负责显示设置项并发出信号，不直接读写配置文件
import os
import sys

import lzytools
import lzytools_Qt
from PySide6.QtCore import QEvent, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QSpinBox, QToolButton, QWidget)

from components.page_setting.res.icon_base64 import ICON_CHOOSE, ICON_OPEN, ICON_BLACK_LIST, ICON_WHITE_LIST
from components.page_setting.res.ui_page_setting import Ui_Form


class SettingViewer(QWidget):
    """设置模块的界面组件"""

    ChangeArchiveModelTest = Signal(bool, name="修改为测试模式")
    ChangeArchiveModelExtract = Signal(bool, name="修改为解压模式")
    ChangePreFilterModeDefault = Signal(bool, name="修改文件预筛选模式为默认模式")
    ChangePreFilterModeBlackList = Signal(bool, name="修改文件预筛选模式为黑名单模式")
    ChangePreFilterModeBlackListRule = Signal(list, name="修改文件预筛选模式的黑名单规则")
    ChangePreFilterModeWhiteList = Signal(bool, name="修改文件预筛选模式为白名单模式")
    ChangePreFilterModeWhiteListRule = Signal(list, name="修改文件预筛选模式的白名单规则")
    ChangeTryUnknownFiletype = Signal(bool, name="修改处理未知格式的文件")
    ChangeReadPasswordFromFilename = Signal(bool, name="修改从文件名中读取密码")
    ChangeWriteFilenameT = Signal(bool, name="修改测试模式的密码写入文件名")
    ChangeWriteFilenameLeftPart = Signal(str, name="修改密码格式左边部分")
    ChangeWriteFilenameRightPart = Signal(str, name="修改密码格式右边部分")
    ChangeWriteFilenamePosition = Signal(str, name="修改密码格式位置")
    ChangeExtractModelSmart = Signal(bool, name="修改智能解压模式")
    ChangeExtractModelDirect = Signal(bool, name="修改直接解压模式")
    ChangeExtractModelSameFolder = Signal(bool, name="修改同名目录解压模式")
    ChangeRecursiveExtract = Signal(bool, name="修改递归解压")
    ChangeDeleteFile = Signal(bool, name="修改解压成功后的源文件操作-删除文件")
    ChangeMoveOriginFileAfterSuccess = Signal(bool, name="修改解压成功后的源文件操作-移动到指定路径")
    ChangePathMoveOriginFileAfterSuccess = Signal(str, name="修改解压成功后的源文件操作-移动到的指定路径")
    ChangeWriteFilenameE = Signal(bool, name="修改解压成功后的源文件操作-密码写入文件名")
    ChangeInsertCharToFilenameAfterSuccess = Signal(bool, name="修改解压成功后的源文件操作-向文件名中添加指定文本")
    ChangeInsertCharToFilenameAfterSuccessPosition = Signal(str,
                                                            name="修改解压成功后的源文件操作-向文件名中添加指定文本的位置")
    ChangeInsertCharToFilenameAfterSuccessChar = Signal(str, name="修改解压成功后的源文件操作-向文件名中添加的指定文本")
    ChangeMoveOriginFileAfterFailure = Signal(bool, name="修改解压失败后的源文件操作-移动到指定路径")
    ChangePathMoveOriginFileAfterFailure = Signal(str, name="修改解压失败后的源文件操作-移动到的指定路径")
    ChangeInsertCharToFilenameAfterFailure = Signal(bool, name="修改解压失败后的源文件操作-向文件名中添加指定文本")
    ChangeInsertCharToFilenameAfterFailurePosition = Signal(str,
                                                            name="修改解压失败后的源文件操作-向文件名中添加指定文本的位置")
    ChangeInsertCharToFilenameAfterFailureChar = Signal(str, name="修改解压失败后的源文件操作-向文件名中添加的指定文本")
    ChangeCoverModel = Signal(str, name="修改覆盖模式")
    ChangeBreakFolder = Signal(bool, name="修改解散文件夹")
    ChangeBreakFolderModel = Signal(str, name="修改解散文件夹模式")
    ChangeExtractOutputFolder = Signal(bool, name="修改是否解压至指定目录")
    ChangeExtractOutputFolderPath = Signal(str, name="修改解压输出目录")
    ChangeExtractFilter = Signal(bool, name="修改解压文件过滤器")
    ChangeExtractFilterRule = Signal(str, name="修改解压文件过滤器规则")
    Change7ZipPath = Signal(str, name="修改7zip路径")
    ChangeTopWindow = Signal(bool, name="修改窗口置顶")
    ChangeLockSize = Signal(bool, name="修改锁定窗口大小")
    ChangeConcurrentExtract = Signal(bool, name="修改并发解压")
    ChangeConcurrentMaxWorkers = Signal(int, name="修改最大并发数")
    ChangeConcurrentCheckInterval = Signal(int, name="修改性能检测间隔")
    ChangeConcurrentAdaptive = Signal(bool, name="修改按实时性能自适应")
    ChangeIntegrityTest = Signal(bool, name="修改完整性测试")
    ChangeIntegrityMaxWorkers = Signal(int, name="修改完整性测试的并发数")
    ChangeIntegrityCheckInterval = Signal(int, name="修改完整性测试的检测间隔")
    ChangeIntegrityAdaptive = Signal(bool, name="修改完整性测试按实时性能自适应")
    ChangeTempFileMode = Signal(bool, name="修改临时文件模式")
    ChangeTempFilePath = Signal(str, name="修改临时文件目录")
    ChangeDeleteDirectly = Signal(bool, name="修改删除源文件时是否直接删除")
    ChangeAlbumRename = Signal(bool, name="修改图册文件夹自动命名")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_Form()
        self.ui.setupUi(self)

        self._bind_signal()
        self._set_icon()
        # 任务运行期间会锁定设置项，动态创建的子参数也要跟随锁定状态
        self._ui_locked = False
        self._build_concurrent_widgets()
        self._bind_concurrent_signal()
        self._build_integrity_widgets()
        self._bind_integrity_signal()
        self._build_temp_file_widgets()
        self._bind_temp_file_signal()
        self._bind_album_rename_signal()

        # 规则输入停止 1 秒后再发出信号，避免每输入一个字符都写配置文件
        self._timer_black_list_rule = self._create_rule_timer(self._emit_black_list_rule)
        self._timer_white_list_rule = self._create_rule_timer(self._emit_white_list_rule)

        # 屏蔽下拉框的滚轮事件，避免误改设置
        for combo in [self.ui.comboBox_break_folder, self.ui.comboBox_pw_position, self.ui.comboBox_cover_file]:
            combo.installEventFilter(self)

        # 同一父控件下的 radioButton 默认互斥（单选），这里额外支持再次点击已选项以取消选中（全不选）
        self._toggle_radios = [
            self.ui.radioButton_delete_origin,
            self.ui.radioButton_move_origin_file_after_success,
            self.ui.radioButton_write_filename_e,
            self.ui.radioButton_insert_char_to_filename_after_success,
            self.ui.radioButton_move_origin_file_after_failure,
            self.ui.radioButton_insert_char_to_filename_after_failure,
        ]
        for radio in self._toggle_radios:
            radio.installEventFilter(self)

    # region 通用方法
    def lock(self):
        """锁定全部设置项，禁止修改"""
        self._set_enable(False)

    def unlock(self):
        """解锁全部设置项，允许修改"""
        self._set_enable(True)

    def _create_rule_timer(self, timeout_slot):
        """创建规则输入框使用的单次延时定时器"""
        timer = QTimer()
        timer.setInterval(1000)
        timer.setSingleShot(True)
        timer.timeout.connect(timeout_slot)
        return timer

    def _choose_dirpath(self):
        """打开对话框，选择指定解压目录"""
        dirpath = QFileDialog.getExistingDirectory(self, "指定解压输出目录")
        if dirpath:
            self.ui.lineEdit_extract_output_folder.setText(dirpath)

    def _choose_7zip_path(self):
        """打开对话框，选择指定的 7zip 路径"""
        path, _ = QFileDialog.getOpenFileName(self, "选择7Zip路径", filter="7z.exe (7z.exe)")
        if not path:
            return
        path = os.path.normpath(path)
        if os.path.basename(path) != '7z.exe':
            return

        # 如果 7zip 文件在程序目录下，则转换为相对路径
        app_parent = os.path.normpath(os.path.dirname(sys.argv[0]))
        if lzytools.file.is_subpath(app_parent, path):
            path = os.path.join('.\\', os.path.relpath(path, app_parent))
        self.ui.lineEdit_7zip_path.setText(path)

    def _open_dirpath(self):
        """打开指定的解压目录"""
        dirpath = self.ui.lineEdit_extract_output_folder.text()
        if dirpath:
            os.startfile(dirpath)

    def _set_icon(self):
        """设置各按钮的图标"""
        icon_buttons = [
            (self.ui.toolButton_open_black_list, ICON_BLACK_LIST),
            (self.ui.toolButton_open_white_list, ICON_WHITE_LIST),
            (self.ui.toolButton_choose, ICON_CHOOSE),
            (self.ui.toolButton_open, ICON_OPEN),
            (self.ui.toolButton_choose_7zip_path, ICON_CHOOSE),
        ]
        for button, icon in icon_buttons:
            button.setIcon(lzytools_Qt.convert_base64_image_to_pixmap(icon))

    def _set_enable(self, is_enable: bool):
        """批量启用/禁用可操作的设置项"""
        self._ui_locked = not is_enable
        widgets = [
            self.ui.radioButton_mode1_test,
            self.ui.radioButton_mode1_extract,
            self.ui.radioButton_pre_filter_mode_default,
            self.ui.radioButton_pre_filter_mode_black_list,
            self.ui.radioButton_pre_filter_mode_white_list,
            self.ui.toolButton_open_black_list,
            self.ui.toolButton_open_white_list,
            self.ui.checkBox_read_password_from_filename,
            self.ui.checkBox_try_unknown_filetype,
            self.ui.lineEdit_7zip_path,
            self.ui.widget_test,
            self.ui.widget_extract,
            # 动态创建的并发解压 / 完整性测试控件不在 Designer 里，需单独纳入
            self.checkBox_concurrent_extract,
            self.checkBox_integrity_test,
            self.checkBox_temp_file_mode,
            self.checkBox_delete_directly,
            self.checkBox_album_rename,
        ]
        for widget in widgets:
            widget.setEnabled(is_enable)

        # 子参数的可用性还要受各自父开关约束，锁定/解锁后重新算一次
        self._update_concurrent_enable()
        self._update_integrity_enable()
        self._update_temp_file_enable()

    def _check_radio(self, checked_widget, other_widgets):
        """选中指定单选按钮，并取消同组其他按钮的选中状态"""
        checked_widget.setChecked(True)
        for widget in other_widgets:
            widget.setChecked(False)

    def _show_settings(self, is_extract: bool):
        """显示解压模式或测试模式对应的设置区域"""
        self.ui.widget_extract.setVisible(is_extract)
        self.ui.widget_test.setVisible(not is_extract)

    def _fill_text_edit(self, text_edit, rules):
        """用规则列表刷新文本框内容"""
        text_edit.clear()
        for rule in rules:
            if rule:
                text_edit.append(rule)

    def _emit_rules(self, text_edit, signal):
        """把文本框中的非空行作为规则列表发出"""
        rules = []
        for line in text_edit.toPlainText().split('\n'):
            if line:
                rules.append(line)
        signal.emit(rules)

    # endregion

    # region 设置选项的显示方法
    def set_setting_model_extract(self):
        """设置压缩包处理模式：解压模式"""
        self._check_radio(self.ui.radioButton_mode1_extract, [self.ui.radioButton_mode1_test])
        self._show_settings(True)
        self.ChangeArchiveModelExtract.emit(True)

    def set_setting_model_test(self):
        """设置压缩包处理模式：测试模式"""
        self._check_radio(self.ui.radioButton_mode1_test, [self.ui.radioButton_mode1_extract])
        self._show_settings(False)
        self.ChangeArchiveModelTest.emit(True)

    def set_setting_pre_filter_mode_default(self):
        """设置文件预筛选模式：默认模式"""
        self._check_radio(self.ui.radioButton_pre_filter_mode_default, [
            self.ui.radioButton_pre_filter_mode_black_list,
            self.ui.radioButton_pre_filter_mode_white_list,
        ])

    def set_setting_pre_filter_mode_black_list(self):
        """设置文件预筛选模式：黑名单模式"""
        self._check_radio(self.ui.radioButton_pre_filter_mode_black_list, [
            self.ui.radioButton_pre_filter_mode_default,
            self.ui.radioButton_pre_filter_mode_white_list,
        ])

    def set_setting_pre_filter_mode_white_list(self):
        """设置文件预筛选模式：白名单模式"""
        self._check_radio(self.ui.radioButton_pre_filter_mode_white_list, [
            self.ui.radioButton_pre_filter_mode_default,
            self.ui.radioButton_pre_filter_mode_black_list,
        ])

    def set_setting_pre_filter_mode_black_list_rule(self, rules):
        """设置文件预筛选模式：黑名单模式规则"""
        self._fill_text_edit(self.ui.textEdit_black_list, rules)

    def set_setting_pre_filter_mode_white_list_rule(self, rules):
        """设置文件预筛选模式：白名单模式规则"""
        self._fill_text_edit(self.ui.textEdit_white_list, rules)

    def set_setting_is_try_unknown_filetype(self, is_enable: bool):
        """通用选项：设置是否尝试处理未知格式的文件"""
        self.ui.checkBox_try_unknown_filetype.setChecked(is_enable)

    def set_setting_is_read_password_from_filename(self, is_enable: bool):
        """通用选项：设置是否尝试从文件名中读取密码"""
        self.ui.checkBox_read_password_from_filename.setChecked(is_enable)

    def set_setting_write_filename_t(self, is_enable: bool):
        """测试模式选项：检索到正确密码后是否将其写入文件名"""
        self.ui.checkBox_write_filename_t.setChecked(is_enable)
        self._show_setting_write_filename(is_enable)

    def _show_setting_write_filename(self, is_show: bool):
        """显示/隐藏写入文件名选项的子选项"""
        self.ui.widget_write_filename.setVisible(is_show)

    def set_setting_write_filename_left_part(self, text: str):
        """测试模式选项：将密码写入文件名时的左侧字符"""
        self.ui.lineEdit_left_word.setText(text)

    def set_setting_write_filename_right_part(self, text: str):
        """测试模式选项：将密码写入文件名时的右侧字符"""
        self.ui.lineEdit_right_word.setText(text)

    def set_setting_write_filename_position(self, option: str):
        """测试模式选项：将密码写入文件名时的位置（option 为下拉框选项文本）"""
        self.ui.comboBox_pw_position.setCurrentText(option)

    def set_setting_write_filename_preview(self, preview: str):
        """测试模式选项：将密码写入文件名时的文件名示例"""
        self.ui.label_preview_filename.setText(preview)

    def set_setting_extract_model_smart(self):
        """解压模式选项：智能解压（逻辑类似于 BandiZip）"""
        self._check_radio(self.ui.radioButton_mode2_smart_extract, [
            self.ui.radioButton_mode2_direct_extract,
            self.ui.radioButton_mode2_extract_same_folder,
        ])

    def set_setting_extract_model_direct(self):
        """解压模式选项：直接解压（不对结果进行处理）"""
        self._check_radio(self.ui.radioButton_mode2_direct_extract, [
            self.ui.radioButton_mode2_smart_extract,
            self.ui.radioButton_mode2_extract_same_folder,
        ])

    def set_setting_extract_model_same_folder(self):
        """解压模式选项：解压到同名目录"""
        self._check_radio(self.ui.radioButton_mode2_extract_same_folder, [
            self.ui.radioButton_mode2_smart_extract,
            self.ui.radioButton_mode2_direct_extract,
        ])

    def set_setting_recursive_extract(self, is_enable: bool):
        """解压模式选项：完成解压任务后是否进行递归解压"""
        self.ui.checkBox_recursive_extract.setChecked(is_enable)





    def set_setting_delete_file(self, is_enable: bool):
        """解压模式选项：解压成功后删除源文件"""
        self.ui.radioButton_delete_origin.setChecked(is_enable)

    def set_setting_is_move_origin_file_after_success(self, is_enable: bool):
        """解压模式选项：解压成功后移动源文件"""
        self.ui.radioButton_move_origin_file_after_success.setChecked(is_enable)
        self._show_setting_move_origin_file_after_success(is_enable)

    def set_setting_path_move_origin_file_after_success(self, path: str):
        """解压模式选项：解压成功后移动源文件的指定路径"""
        self.ui.lineEdit_move_origin_file_after_success.setText(path)

    def _show_setting_move_origin_file_after_success(self, is_show: bool):
        """显示/隐藏解压成功后移动源文件的路径输入框"""
        self.ui.lineEdit_move_origin_file_after_success.setVisible(is_show)

    def set_setting_write_filename_e(self, is_enable: bool):
        """解压模式选项：解压成功后是否将密码写入源文件的文件名"""
        self.ui.radioButton_write_filename_e.setChecked(is_enable)

    def set_setting_is_insert_char_to_filename_after_success(self, is_enable: bool):
        """解压模式选项：解压成功后向文件名中添加指定文本"""
        self.ui.radioButton_insert_char_to_filename_after_success.setChecked(is_enable)
        self._show_setting_insert_char_to_filename_after_success(is_enable)

    def set_setting_position_insert_char_to_filename_after_success(self, option: str):
        """解压模式选项：解压成功后向文件名中添加指定文本的位置"""
        self.ui.comboBox_insert_char_to_filename_after_success_position.setCurrentText(option)

    def set_setting_char_insert_char_to_filename_after_success(self, char: str):
        """解压模式选项：解压成功后向文件名中添加的指定文本"""
        self.ui.lineEdit_insert_char_to_filename_after_success_char.setText(char)

    def _show_setting_insert_char_to_filename_after_success(self, is_show: bool):
        """显示/隐藏解压成功后向文件名中添加指定文本的区域"""
        self.ui.widget_insert_char_to_filename_after_success.setVisible(is_show)




    def set_setting_is_move_origin_file_after_failure(self, is_enable: bool):
        """解压模式选项：解压失败后移动源文件"""
        self.ui.radioButton_move_origin_file_after_failure.setChecked(is_enable)
        self._show_setting_move_origin_file_after_failure(is_enable)

    def set_setting_path_move_origin_file_after_failure(self, path: str):
        """解压模式选项：解压失败后移动源文件的指定路径"""
        self.ui.lineEdit_move_origin_file_after_failure.setText(path)

    def _show_setting_move_origin_file_after_failure(self, is_show: bool):
        """显示/隐藏解压失败后移动源文件的路径输入框"""
        self.ui.lineEdit_move_origin_file_after_failure.setVisible(is_show)

    def set_setting_is_insert_char_to_filename_after_failure(self, is_enable: bool):
        """解压模式选项：解压失败后向文件名中添加指定文本"""
        self.ui.radioButton_insert_char_to_filename_after_failure.setChecked(is_enable)
        self._show_setting_insert_char_to_filename_after_failure(is_enable)

    def set_setting_position_insert_char_to_filename_after_failure(self, option: str):
        """解压模式选项：解压失败后向文件名中添加指定文本的位置"""
        self.ui.comboBox_insert_char_to_filename_after_failure_position.setCurrentText(option)

    def set_setting_char_insert_char_to_filename_after_failure(self, char: str):
        """解压模式选项：解压失败后向文件名中添加的指定文本"""
        self.ui.lineEdit_insert_char_to_filename_after_failure_char.setText(char)

    def _show_setting_insert_char_to_filename_after_failure(self, is_show: bool):
        """显示/隐藏解压失败后向文件名中添加指定文本的区域"""
        self.ui.widget_insert_char_to_filename_after_failure.setVisible(is_show)

    def set_setting_cover_model(self, option: str):
        """解压模式选项：设置重名文件覆盖模式（option 为下拉框选项文本）"""
        self.ui.comboBox_cover_file.setCurrentText(option)

    def set_setting_break_folder(self, is_enable: bool):
        """解压模式选项：完成单个解压任务后是否解散文件夹"""
        self.ui.checkBox_break_folder.setChecked(is_enable)

    def set_setting_break_folder_model(self, option: str):
        """解压模式选项：解散文件夹的模式（option 为下拉框选项文本）"""
        self.ui.comboBox_break_folder.setCurrentText(option)

    def set_setting_extract_to_folder(self, is_enable: bool):
        """解压模式选项：是否解压至指定目录"""
        self.ui.checkBox_extract_output_folder.setChecked(is_enable)
        self._show_setting_extract_to_folder(is_enable)

    def set_setting_extract_output_folder(self, dirpath: str):
        """解压模式选项：设置解压输出目录"""
        self.ui.lineEdit_extract_output_folder.setText(dirpath)
        self.ui.lineEdit_extract_output_folder.setToolTip(dirpath)

    def _show_setting_extract_to_folder(self, is_show: bool):
        """显示/隐藏解压至指定目录选项"""
        self.ui.lineEdit_extract_output_folder.setVisible(is_show)
        self.ui.toolButton_choose.setVisible(is_show)
        self.ui.toolButton_open.setVisible(is_show)

    def set_setting_filter(self, is_enable: bool):
        """解压模式选项：解压时是否过滤文件"""
        self.ui.checkBox_extract_filter.setChecked(is_enable)
        self._show_setting_filter(is_enable)

    def set_setting_filter_rule(self, rule: str):
        """解压模式选项：设置过滤文件规则"""
        self.ui.plainTextEdit_extract_filter_rule.setPlainText(rule)

    def _show_setting_filter(self, is_show: bool):
        """显示/隐藏过滤文件规则选项"""
        self.ui.plainTextEdit_extract_filter_rule.setVisible(is_show)

    def set_setting_7zip_path(self, filepath: str):
        """设置 7zip 路径"""
        self.ui.lineEdit_7zip_path.setText(filepath)

    def set_top_window(self, is_enable: bool):
        """设置是否置顶窗口"""
        self.ui.checkBox_top_window.setChecked(is_enable)

    def set_lock_size(self, is_enable: bool):
        """设置是否锁定窗口大小"""
        self.ui.checkBox_lock_size.setChecked(is_enable)

    # region 并发解压设置控件
    def _build_concurrent_widgets(self):
        """动态构建并发解压设置区。

        这些控件没有写在 Qt Designer 生成的 ui_page_setting.py 里，
        而是在代码中插入，原因是该文件由 Designer 自动生成，手工修改
        会在下次重新生成时被覆盖。插入位置紧跟「锁定窗口大小」之后。
        """
        from PySide6.QtWidgets import QFrame

        layout = self.ui.verticalLayout_2

        self._line_concurrent = QFrame(self.ui.scrollAreaWidgetContents)
        self._line_concurrent.setFrameShape(QFrame.Shape.HLine)
        self._line_concurrent.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(self._line_concurrent)

        self.checkBox_concurrent_extract = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_concurrent_extract.setObjectName('checkBox_concurrent_extract')
        self.checkBox_concurrent_extract.setText('并发解压（多任务同时处理，显著提速）')
        self.checkBox_concurrent_extract.setToolTip(
            '同时解压多个压缩包。解压工作由 7z 外部进程完成，'
            '因此多任务可以真正并行，批量处理时速度提升明显。')
        layout.addWidget(self.checkBox_concurrent_extract)

        self.checkBox_concurrent_adaptive = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_concurrent_adaptive.setObjectName('checkBox_concurrent_adaptive')
        self.checkBox_concurrent_adaptive.setText('按实时剩余性能自动调节并发数（推荐）')
        self.checkBox_concurrent_adaptive.setToolTip(
            '持续监测 CPU 与内存的剩余量，只使用剩余性能的 90%，'
            '系统繁忙时自动减少并发，空闲时逐步增加，避免拖慢其他程序。')
        layout.addWidget(self.checkBox_concurrent_adaptive)

        # 最大并发数
        row_workers = QHBoxLayout()
        row_workers.setContentsMargins(0, 0, 0, 0)
        self.label_concurrent_workers = QLabel('最大并发数', self.ui.scrollAreaWidgetContents)
        row_workers.addWidget(self.label_concurrent_workers)
        self.spinBox_concurrent_workers = QSpinBox(self.ui.scrollAreaWidgetContents)
        self.spinBox_concurrent_workers.setObjectName('spinBox_concurrent_workers')
        self.spinBox_concurrent_workers.setRange(0, 8)
        self.spinBox_concurrent_workers.setSpecialValueText('自动')
        self.spinBox_concurrent_workers.setToolTip(
            '同时解压的压缩包数量上限。0 表示自动，按 CPU 物理核心数推算；'
            '实测并发收益在 4 以后迅速饱和，超过 8 基本没有意义。')
        row_workers.addWidget(self.spinBox_concurrent_workers)
        row_workers.addStretch()
        layout.addLayout(row_workers)

        # 性能检测间隔
        row_interval = QHBoxLayout()
        row_interval.setContentsMargins(0, 0, 0, 0)
        self.label_concurrent_interval = QLabel('性能检测间隔', self.ui.scrollAreaWidgetContents)
        row_interval.addWidget(self.label_concurrent_interval)
        self.spinBox_concurrent_interval = QSpinBox(self.ui.scrollAreaWidgetContents)
        self.spinBox_concurrent_interval.setObjectName('spinBox_concurrent_interval')
        self.spinBox_concurrent_interval.setRange(1, 300)
        self.spinBox_concurrent_interval.setSuffix(' 秒')
        self.spinBox_concurrent_interval.setToolTip(
            '每隔多久检测一次系统性能。推荐 5 秒：检测极快（约 8 毫秒），'
            '能及时跟随负载变化。设为 30 秒以上只适合单个超大文件的场景，'
            '因为短任务的整个生命周期可能都不会触发一次检测。')
        row_interval.addWidget(self.spinBox_concurrent_interval)
        row_interval.addStretch()
        layout.addLayout(row_interval)

    def _bind_concurrent_signal(self):
        """绑定动态创建的并发解压控件信号"""
        self.checkBox_concurrent_extract.stateChanged.connect(self.ChangeConcurrentExtract.emit)
        self.checkBox_concurrent_adaptive.stateChanged.connect(self.ChangeConcurrentAdaptive.emit)
        self.spinBox_concurrent_workers.valueChanged.connect(self.ChangeConcurrentMaxWorkers.emit)
        self.spinBox_concurrent_interval.valueChanged.connect(self.ChangeConcurrentCheckInterval.emit)
        # 勾选状态变化后同步更新各参数的可用性
        self.checkBox_concurrent_extract.stateChanged.connect(self._update_concurrent_enable)
        self.checkBox_concurrent_adaptive.stateChanged.connect(self._update_concurrent_enable)

    def set_concurrent_extract(self, is_enable: bool):
        """设置是否启用并发解压"""
        self.checkBox_concurrent_extract.setChecked(is_enable)
        self._update_concurrent_enable()

    def set_concurrent_adaptive(self, is_enable: bool):
        """设置是否按实时性能自适应"""
        self.checkBox_concurrent_adaptive.setChecked(is_enable)
        self._update_concurrent_enable()

    def set_concurrent_max_workers(self, workers: int):
        """设置最大并发数（0 表示自动）"""
        self.spinBox_concurrent_workers.setValue(max(0, int(workers)))

    def set_concurrent_check_interval(self, interval: int):
        """设置性能检测间隔（秒）"""
        self.spinBox_concurrent_interval.setValue(max(1, int(interval)))

    def _update_concurrent_enable(self):
        """并发关闭时禁用相关参数，避免误以为设置生效"""
        enabled = self.checkBox_concurrent_extract.isChecked() and not self._ui_locked
        self.checkBox_concurrent_adaptive.setEnabled(enabled)
        adaptive_on = enabled and self.checkBox_concurrent_adaptive.isChecked()
        # 自适应关闭时才允许手动指定并发数，避免两个设置互相矛盾
        self.label_concurrent_workers.setEnabled(enabled and not adaptive_on)
        self.spinBox_concurrent_workers.setEnabled(enabled and not adaptive_on)
        self.label_concurrent_interval.setEnabled(enabled and adaptive_on)
        self.spinBox_concurrent_interval.setEnabled(enabled and adaptive_on)

    # endregion

    # region 完整性测试设置控件
    def _build_integrity_widgets(self):
        """动态构建完整性测试设置区（理由同并发解压控件）"""
        from PySide6.QtWidgets import QFrame

        layout = self.ui.verticalLayout_2

        self._line_integrity = QFrame(self.ui.scrollAreaWidgetContents)
        self._line_integrity.setFrameShape(QFrame.Shape.HLine)
        self._line_integrity.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(self._line_integrity)

        self.checkBox_integrity_test = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_integrity_test.setObjectName('checkBox_integrity_test')
        self.checkBox_integrity_test.setText('完整性测试（逐字节校验整个压缩包）')
        self.checkBox_integrity_test.setToolTip(
            '开启后会把压缩包完整解开并逐字节比对 CRC，能发现数据损坏、'
            '后台下载未完成、文件被截断等问题。\n'
            '\n'
            '关闭后不再校验整个压缩包，因此不会发现其他文件的损坏。\n'
            '\n'
            '关于速度：无论开关与否，都必须让 7z 实际解密包内文件才能判定密码，'
            '没有其他可靠手段。错误密码在第一个数据块就会失败（约 70ms，'
            '与包体积无关），所以关闭后省下的只是「命中正确密码那一次」的'
            '全量解密开销，且每个包只省一次，与候选密码个数无关。\n'
            '\n'
            '该收益只在包足够大时才明显（实测 220MB 非固实包快约 13%）。'
            '固实压缩包、或包内可省数据量不足 160MB 时，程序会自动回落到'
            '全量校验，行为与开启时一致，不会变慢。\n'
            '\n'
            '需要逐字节确认数据完整性时请开启。')
        layout.addWidget(self.checkBox_integrity_test)

        self.checkBox_integrity_adaptive = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_integrity_adaptive.setObjectName('checkBox_integrity_adaptive')
        self.checkBox_integrity_adaptive.setText('按实时剩余性能自动调节并发数（推荐）')
        self.checkBox_integrity_adaptive.setToolTip(
            '持续监测 CPU 与内存的剩余量，只使用剩余性能的 90%，'
            '系统繁忙时自动减少并发，空闲时逐步增加。')
        layout.addWidget(self.checkBox_integrity_adaptive)

        # 最大并发数
        row_workers = QHBoxLayout()
        row_workers.setContentsMargins(0, 0, 0, 0)
        self.label_integrity_workers = QLabel('最大并发数', self.ui.scrollAreaWidgetContents)
        row_workers.addWidget(self.label_integrity_workers)
        self.spinBox_integrity_workers = QSpinBox(self.ui.scrollAreaWidgetContents)
        self.spinBox_integrity_workers.setObjectName('spinBox_integrity_workers')
        self.spinBox_integrity_workers.setRange(0, 8)
        self.spinBox_integrity_workers.setSpecialValueText('自动')
        self.spinBox_integrity_workers.setToolTip(
            '同时校验的压缩包数量上限。0 表示自动，按 CPU 物理核心数推算；'
            '设为 1 等价于串行处理。')
        row_workers.addWidget(self.spinBox_integrity_workers)
        row_workers.addStretch()
        layout.addLayout(row_workers)

        # 检测间隔
        row_interval = QHBoxLayout()
        row_interval.setContentsMargins(0, 0, 0, 0)
        self.label_integrity_interval = QLabel('性能检测间隔', self.ui.scrollAreaWidgetContents)
        row_interval.addWidget(self.label_integrity_interval)
        self.spinBox_integrity_interval = QSpinBox(self.ui.scrollAreaWidgetContents)
        self.spinBox_integrity_interval.setObjectName('spinBox_integrity_interval')
        self.spinBox_integrity_interval.setRange(1, 300)
        self.spinBox_integrity_interval.setSuffix(' 秒')
        self.spinBox_integrity_interval.setToolTip(
            '每隔多久检测一次系统性能。推荐 5 秒。')
        row_interval.addWidget(self.spinBox_integrity_interval)
        row_interval.addStretch()
        layout.addLayout(row_interval)

        self._update_integrity_enable()

    def _bind_integrity_signal(self):
        """绑定动态创建的完整性测试控件信号"""
        self.checkBox_integrity_test.stateChanged.connect(self.ChangeIntegrityTest.emit)
        self.checkBox_integrity_adaptive.stateChanged.connect(self.ChangeIntegrityAdaptive.emit)
        self.spinBox_integrity_workers.valueChanged.connect(self.ChangeIntegrityMaxWorkers.emit)
        self.spinBox_integrity_interval.valueChanged.connect(self.ChangeIntegrityCheckInterval.emit)
        self.checkBox_integrity_test.stateChanged.connect(self._update_integrity_enable)
        self.checkBox_integrity_adaptive.stateChanged.connect(self._update_integrity_enable)

    def set_integrity_test(self, is_enable: bool):
        """设置是否启用完整性测试"""
        self.checkBox_integrity_test.setChecked(is_enable)
        self._update_integrity_enable()

    def set_integrity_adaptive(self, is_enable: bool):
        """设置完整性测试是否按实时性能自适应"""
        self.checkBox_integrity_adaptive.setChecked(is_enable)
        self._update_integrity_enable()

    def set_integrity_max_workers(self, workers: int):
        """设置完整性测试的最大并发数（0 表示自动）"""
        self.spinBox_integrity_workers.setValue(max(0, int(workers)))

    def set_integrity_check_interval(self, interval: int):
        """设置完整性测试的检测间隔（秒）"""
        self.spinBox_integrity_interval.setValue(max(1, int(interval)))

    def _update_integrity_enable(self):
        """完整性测试关闭时禁用相关参数，避免误以为设置生效"""
        enabled = self.checkBox_integrity_test.isChecked() and not self._ui_locked
        self.checkBox_integrity_adaptive.setEnabled(enabled)
        adaptive_on = enabled and self.checkBox_integrity_adaptive.isChecked()
        self.label_integrity_workers.setEnabled(enabled and not adaptive_on)
        self.spinBox_integrity_workers.setEnabled(enabled and not adaptive_on)
        self.label_integrity_interval.setEnabled(enabled and adaptive_on)
        self.spinBox_integrity_interval.setEnabled(enabled and adaptive_on)

    # endregion

    # region 临时文件模式与删除方式
    def _build_temp_file_widgets(self):
        """动态构建「临时文件模式」与「直接删除源文件」设置项"""
        from PySide6.QtWidgets import QFrame

        layout = self.ui.verticalLayout_2

        self._line_temp_file = QFrame(self.ui.scrollAreaWidgetContents)
        self._line_temp_file.setFrameShape(QFrame.Shape.HLine)
        self._line_temp_file.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(self._line_temp_file)

        self.checkBox_temp_file_mode = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_temp_file_mode.setObjectName('checkBox_temp_file_mode')
        self.checkBox_temp_file_mode.setText('临时文件模式（解压先写到指定目录，完成后再移回）')
        self.checkBox_temp_file_mode.setToolTip(
            '解压产生的中间文件先写到下面指定的目录，全部解压完成后再整体'
            '移动到压缩包所在位置。\n'
            '\n'
            '实测结论：只有「少量超大文件」才明显有收益。\n'
            '  20 个 4MB 文件（解压后 80MB）：7.04s → 2.36s，约 3.0 倍\n'
            '  400 个 250KB 文件（解压后 100MB）：0.38s → 0.99s，约 0.4 倍\n'
            '  2100 个小文件（解压后 365MB）：3.17s → 6.36s，约 0.5 倍\n'
            '\n'
            '原因是解压阶段其实省不了多少时间（机械盘顺序写并不慢），'
            '而最后整目录移动等于把数据又写了一遍：文件越碎、体积越大，'
            '这一步越亏。文件数多时反而会慢一倍以上。\n'
            '\n'
            '因此默认关闭。压缩包内主要是几个大文件、且临时目录确实在另一块'
            '更快的盘上时，再考虑开启；碎片化的小文件建议保持关闭。\n'
            '代价是解压过程中会额外占用临时目录的可用空间。')
        layout.addWidget(self.checkBox_temp_file_mode)

        row_temp_path = QHBoxLayout()
        row_temp_path.setContentsMargins(0, 0, 0, 0)
        self.label_temp_file_path = QLabel('临时文件目录', self.ui.scrollAreaWidgetContents)
        row_temp_path.addWidget(self.label_temp_file_path)
        self.lineEdit_temp_file_path = QLineEdit(self.ui.scrollAreaWidgetContents)
        self.lineEdit_temp_file_path.setObjectName('lineEdit_temp_file_path')
        self.lineEdit_temp_file_path.setPlaceholderText('留空使用系统临时目录')
        self.lineEdit_temp_file_path.setToolTip(
            '解压中间文件的存放目录。留空表示使用系统临时目录'
            '（通常是 C 盘的用户临时目录）。')
        row_temp_path.addWidget(self.lineEdit_temp_file_path)
        self.toolButton_temp_file_path = QToolButton(self.ui.scrollAreaWidgetContents)
        self.toolButton_temp_file_path.setObjectName('toolButton_temp_file_path')
        self.toolButton_temp_file_path.setText('…')
        self.toolButton_temp_file_path.setToolTip('选择目录')
        row_temp_path.addWidget(self.toolButton_temp_file_path)
        layout.addLayout(row_temp_path)

        self.checkBox_delete_directly = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_delete_directly.setObjectName('checkBox_delete_directly')
        self.checkBox_delete_directly.setText('删除源文件时不放入回收站')
        self.checkBox_delete_directly.setToolTip(
            '仅在「解压成功后」选择了「删除源文件」时生效。\n'
            '\n'
            '关闭时：被删除的压缩包会放进回收站，误删后还能找回。\n'
            '开启时：直接删除，不经过回收站。速度快、不占用回收站空间，'
            '适合确认无误的大批量清理，但删除后无法通过回收站恢复。')
        layout.addWidget(self.checkBox_delete_directly)

        self._create_album_rename_widgets(layout)

        self._update_temp_file_enable()

    def _create_album_rename_widgets(self, layout):
        """创建图册自动重命名相关控件"""
        line = QFrame(self.ui.scrollAreaWidgetContents)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(line)

        self.checkBox_album_rename = QCheckBox(self.ui.scrollAreaWidgetContents)
        self.checkBox_album_rename.setObjectName('checkBox_album_rename')
        self.checkBox_album_rename.setText('图册文件夹自动命名（去除作品编号与体积标记，重排图片序号）')
        self.checkBox_album_rename.setToolTip(
            '解压结果如果是一个只含图片的文件夹，且名称形如发布方的作品名，'
            '自动规范为「作者-标题」，并把内部图片按顺序重命名。\n'
            '\n'
            '文件夹名示例：\n'
            '  Tomoyo酱 - NO.001 碧蓝航线-黛朵 [20P 43.1MB]\n'
            '    -> Tomoyo酱-碧蓝航线-黛朵\n'
            '  阿包也是兔娘 NO.001 芙兰朵露 [23P 27.2MB]\n'
            '    -> 阿包也是兔娘 芙兰朵露\n'
            '即去掉「NO.001」这样的作品序号，以及尾部的「[20P 43.1MB]」'
            '数量与体积标记，并去除首尾空格。\n'
            '\n'
            '图片按顺序重命名为「作品名_序号」，保证在资源管理器、'
            '图片浏览器里的排序不会乱：\n'
            '  20 张 -> 001 ~ 020（3 位）\n'
            '  200 张 -> 0001 ~ 0200（4 位）\n'
            '序号位数 = 图片总数的位数 + 1。\n'
            '\n'
            '只有「文件夹内全部是图片、没有子文件夹、也没有其他杂项文件」'
            '时才会处理，正常的解压结果目录不会被误改。\n'
            '重名时自动追加「_1」避让，不会覆盖已有文件。\n'
            '与「解散文件夹」互斥：解散后没有文件夹可供命名，该项不生效。')
        layout.addWidget(self.checkBox_album_rename)

        self._update_temp_file_enable()

    def _bind_temp_file_signal(self):
        """绑定临时文件模式相关控件"""
        self.checkBox_temp_file_mode.stateChanged.connect(self.ChangeTempFileMode.emit)
        self.checkBox_delete_directly.stateChanged.connect(self.ChangeDeleteDirectly.emit)
        self.lineEdit_temp_file_path.textChanged.connect(self.ChangeTempFilePath.emit)
        self.checkBox_temp_file_mode.stateChanged.connect(self._update_temp_file_enable)
        self.checkBox_delete_directly.stateChanged.connect(self._update_temp_file_enable)
        self.toolButton_temp_file_path.clicked.connect(self._choose_temp_file_dirpath)

    def _bind_album_rename_signal(self):
        """绑定图册自动重命名相关控件"""
        self.checkBox_album_rename.stateChanged.connect(self.ChangeAlbumRename.emit)

    def _choose_temp_file_dirpath(self):
        """选择临时文件目录"""
        dirpath = QFileDialog.getExistingDirectory(self, '选择临时文件目录')
        if dirpath:
            self.lineEdit_temp_file_path.setText(dirpath)

    def set_temp_file_mode(self, is_enable: bool):
        """设置是否启用临时文件模式"""
        self.checkBox_temp_file_mode.setChecked(is_enable)
        self._update_temp_file_enable()

    def set_temp_file_path(self, path: str):
        """设置临时文件目录"""
        self.lineEdit_temp_file_path.setText(path or '')

    def set_delete_directly(self, is_enable: bool):
        """设置删除源文件时是否直接删除"""
        self.checkBox_delete_directly.setChecked(is_enable)
        self._update_temp_file_enable()

    def set_album_rename(self, is_enable: bool):
        """设置是否启用图册文件夹自动命名"""
        self.checkBox_album_rename.setChecked(is_enable)

    def _update_temp_file_enable(self):
        """临时文件模式关闭时禁用目录选择，避免误以为设置生效"""
        enabled = self.checkBox_temp_file_mode.isChecked() and not self._ui_locked
        self.label_temp_file_path.setEnabled(enabled)
        self.lineEdit_temp_file_path.setEnabled(enabled)
        self.toolButton_temp_file_path.setEnabled(enabled)
        # 「不进回收站」只在选择了删除源文件时才有意义
        delete_enable = self.ui.radioButton_delete_origin.isChecked() and not self._ui_locked
        self.checkBox_delete_directly.setEnabled(delete_enable)

    # endregion

    # region 信号绑定与槽函数
    def _bind_signal(self):
        """把界面控件的信号连接到信号成员或内部槽函数"""
        connections = [
            # 目录与文件选择弹窗
            (self.ui.toolButton_choose.clicked, self._choose_dirpath),
            (self.ui.toolButton_choose_7zip_path.clicked, self._choose_7zip_path),
            (self.ui.toolButton_open.clicked, self._open_dirpath),
            # 压缩包处理模式
            (self.ui.radioButton_mode1_extract.clicked, self._change_archive_model),
            (self.ui.radioButton_mode1_test.clicked, self._change_archive_model),
            # 文件预筛选模式
            (self.ui.radioButton_pre_filter_mode_default.clicked, self._change_pre_filter_model),
            (self.ui.radioButton_pre_filter_mode_black_list.clicked, self._change_pre_filter_model),
            (self.ui.radioButton_pre_filter_mode_white_list.clicked, self._change_pre_filter_model),
            (self.ui.textEdit_black_list.textChanged, self._change_black_list_rule),
            (self.ui.textEdit_white_list.textChanged, self._change_white_list_rule),
            (self.ui.toolButton_open_black_list.clicked, self._open_black_list_page),
            (self.ui.toolButton_open_white_list.clicked, self._open_white_list_page),
            (self.ui.pushButton_return_1.clicked, self._return_to_main_page),
            (self.ui.pushButton_return_2.clicked, self._return_to_main_page),
            # 通用选项
            (self.ui.checkBox_try_unknown_filetype.stateChanged, self.ChangeTryUnknownFiletype.emit),
            (self.ui.checkBox_read_password_from_filename.stateChanged, self.ChangeReadPasswordFromFilename.emit),
            # 测试模式的密码写入文件名
            (self.ui.checkBox_write_filename_t.stateChanged, self.ChangeWriteFilenameT.emit),
            (self.ui.checkBox_write_filename_t.stateChanged, self._show_setting_write_filename),
            (self.ui.lineEdit_left_word.textChanged, self.ChangeWriteFilenameLeftPart.emit),
            (self.ui.lineEdit_right_word.textChanged, self.ChangeWriteFilenameRightPart.emit),
            (self.ui.comboBox_pw_position.currentTextChanged, self.ChangeWriteFilenamePosition.emit),
            # 解压模式
            (self.ui.radioButton_mode2_smart_extract.clicked, self._change_extract_model),
            (self.ui.radioButton_mode2_direct_extract.clicked, self._change_extract_model),
            (self.ui.radioButton_mode2_extract_same_folder.clicked, self._change_extract_model),
            (self.ui.checkBox_recursive_extract.stateChanged, self.ChangeRecursiveExtract.emit),
            # 解压成功后的源文件操作
            (self.ui.radioButton_delete_origin.toggled, self.ChangeDeleteFile.emit),
            # 「不进回收站」只在勾选了删除源文件时可用
            (self.ui.radioButton_delete_origin.toggled, self._update_temp_file_enable),
            (self.ui.radioButton_move_origin_file_after_success.toggled,
             self.ChangeMoveOriginFileAfterSuccess.emit),
            (self.ui.lineEdit_move_origin_file_after_success.textChanged,
             self.ChangePathMoveOriginFileAfterSuccess.emit),
            (self.ui.radioButton_move_origin_file_after_success.toggled,
             self._show_setting_move_origin_file_after_success),
            (self.ui.radioButton_write_filename_e.toggled, self.ChangeWriteFilenameE.emit),
            (self.ui.radioButton_insert_char_to_filename_after_success.toggled,
             self.ChangeInsertCharToFilenameAfterSuccess.emit),
            (self.ui.radioButton_insert_char_to_filename_after_success.toggled,
             self._show_setting_insert_char_to_filename_after_success),
            (self.ui.comboBox_insert_char_to_filename_after_success_position.currentTextChanged,
             self.ChangeInsertCharToFilenameAfterSuccessPosition.emit),
            (self.ui.lineEdit_insert_char_to_filename_after_success_char.textChanged,
             self.ChangeInsertCharToFilenameAfterSuccessChar.emit),
            # 解压失败后的源文件操作
            (self.ui.radioButton_move_origin_file_after_failure.toggled,
             self.ChangeMoveOriginFileAfterFailure.emit),
            (self.ui.radioButton_move_origin_file_after_failure.toggled,
             self._show_setting_move_origin_file_after_failure),
            (self.ui.lineEdit_move_origin_file_after_failure.textChanged,
             self.ChangePathMoveOriginFileAfterFailure.emit),
            (self.ui.radioButton_insert_char_to_filename_after_failure.toggled,
             self.ChangeInsertCharToFilenameAfterFailure.emit),
            (self.ui.radioButton_insert_char_to_filename_after_failure.toggled,
             self._show_setting_insert_char_to_filename_after_failure),
            (self.ui.comboBox_insert_char_to_filename_after_failure_position.currentTextChanged,
             self.ChangeInsertCharToFilenameAfterFailurePosition.emit),
            (self.ui.lineEdit_insert_char_to_filename_after_failure_char.textChanged,
             self.ChangeInsertCharToFilenameAfterFailureChar.emit),
            # 解压设置
            (self.ui.comboBox_cover_file.currentTextChanged, self.ChangeCoverModel.emit),
            (self.ui.checkBox_break_folder.stateChanged, self.ChangeBreakFolder.emit),
            (self.ui.comboBox_break_folder.currentTextChanged, self.ChangeBreakFolderModel.emit),
            (self.ui.checkBox_extract_output_folder.stateChanged, self.ChangeExtractOutputFolder.emit),
            (self.ui.checkBox_extract_output_folder.stateChanged, self._show_setting_extract_to_folder),
            (self.ui.lineEdit_extract_output_folder.textChanged, self.ChangeExtractOutputFolderPath.emit),
            (self.ui.checkBox_extract_filter.stateChanged, self.ChangeExtractFilter.emit),
            (self.ui.checkBox_extract_filter.stateChanged, self._show_setting_filter),
            (self.ui.plainTextEdit_extract_filter_rule.textChanged, self._emit_extract_filter_rule),
            # 窗口设置
            (self.ui.lineEdit_7zip_path.textChanged, self.Change7ZipPath.emit),
            (self.ui.checkBox_top_window.stateChanged, self.ChangeTopWindow.emit),
            (self.ui.checkBox_lock_size.stateChanged, self.ChangeLockSize.emit),
        ]
        for signal, slot in connections:
            signal.connect(slot)

    def _open_black_list_page(self):
        """切换到黑名单规则页"""
        self.ui.stackedWidget.setCurrentIndex(1)

    def _open_white_list_page(self):
        """切换到白名单规则页"""
        self.ui.stackedWidget.setCurrentIndex(2)

    def _return_to_main_page(self):
        """返回设置主页面"""
        self.ui.stackedWidget.setCurrentIndex(0)

    def _emit_extract_filter_rule(self):
        """发出解压过滤规则（文本框信号本身不携带文本）"""
        self.ChangeExtractFilterRule.emit(self.ui.plainTextEdit_extract_filter_rule.toPlainText())

    def _change_archive_model(self):
        if self.ui.radioButton_mode1_extract.isChecked():
            self.ChangeArchiveModelExtract.emit(True)
            self._show_settings(True)
        elif self.ui.radioButton_mode1_test.isChecked():
            self.ChangeArchiveModelTest.emit(True)
            self._show_settings(False)

    def _change_pre_filter_model(self):
        if self.ui.radioButton_pre_filter_mode_default.isChecked():
            self.ChangePreFilterModeDefault.emit(True)
        elif self.ui.radioButton_pre_filter_mode_black_list.isChecked():
            self.ChangePreFilterModeBlackList.emit(True)
        elif self.ui.radioButton_pre_filter_mode_white_list.isChecked():
            self.ChangePreFilterModeWhiteList.emit(True)

    def _change_extract_model(self):
        if self.ui.radioButton_mode2_smart_extract.isChecked():
            self.ChangeExtractModelSmart.emit(True)
        elif self.ui.radioButton_mode2_direct_extract.isChecked():
            self.ChangeExtractModelDirect.emit(True)
        elif self.ui.radioButton_mode2_extract_same_folder.isChecked():
            self.ChangeExtractModelSameFolder.emit(True)

    def _change_black_list_rule(self):
        self._timer_black_list_rule.start()

    def _change_white_list_rule(self):
        self._timer_white_list_rule.start()

    def _emit_black_list_rule(self):
        self._emit_rules(self.ui.textEdit_black_list, self.ChangePreFilterModeBlackListRule)

    def _emit_white_list_rule(self):
        self._emit_rules(self.ui.textEdit_white_list, self.ChangePreFilterModeWhiteListRule)

    def eventFilter(self, obj, event):
        # 屏蔽指定下拉框的滚轮事件，避免误操作
        wheel_filtered_combos = [
            self.ui.comboBox_break_folder,
            self.ui.comboBox_cover_file,
            self.ui.comboBox_pw_position,
        ]
        if event.type() == QEvent.Wheel and obj in wheel_filtered_combos:
            return True
        # 单选按钮：再次点击已选中的按钮时取消选中（全不选）
        if event.type() == QEvent.MouseButtonPress and obj in self._toggle_radios:
            if obj.isChecked():
                obj.setAutoExclusive(False)
                obj.setChecked(False)
                obj.setAutoExclusive(True)
                return True
        return super().eventFilter(obj, event)
    # endregion


if __name__ == "__main__":
    app_ = QApplication()
    program_ui = SettingViewer()
    program_ui.show()
    app_.exec()
