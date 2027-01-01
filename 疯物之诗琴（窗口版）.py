import ctypes
import os
import sys
import time
import mido
import qtawesome as qta

# 修复 system_hotkey 与 pywin32 的兼容性问题
import win32con
if not hasattr(win32con, 'VK_MEDIA_STOP'):
    win32con.VK_MEDIA_STOP = 0xB2
if not hasattr(win32con, 'VK_MEDIA_PLAY_PAUSE'):
    win32con.VK_MEDIA_PLAY_PAUSE = 0xB3
if not hasattr(win32con, 'VK_MEDIA_PREV_TRACK'):
    win32con.VK_MEDIA_PREV_TRACK = 0xB1
if not hasattr(win32con, 'VK_MEDIA_NEXT_TRACK'):
    win32con.VK_MEDIA_NEXT_TRACK = 0xB0

from PyQt5.QtCore import (
    QSize, Qt, QRect, pyqtSignal, QCoreApplication,
    QFileSystemWatcher, QTimer
)
from PyQt5.QtGui import QKeySequence, QIcon, QFont, QFontDatabase
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QListWidget, QApplication,
    QShortcut, QMessageBox, QLineEdit, QHBoxLayout, QSlider,
    QPushButton, QFrame, QGraphicsDropShadowEffect, QComboBox
)
from system_hotkey import (
    SystemHotkey, SystemRegisterError, InvalidKeyError, UnregisterError
)

# 重要：使用模块方式导入，避免 configure 被 read_configure 重新绑定后窗口仍引用旧字典
import 疯物之诗琴 as core
from 疯物之诗琴 import PlayThread, is_admin

if hasattr(sys, 'frozen'):
    os.environ['PATH'] = sys._MEIPASS + ";" + os.environ['PATH']


def load_stylesheet():
    """加载QSS样式表"""
    style_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        'styles', 'theme.qss'
    )
    if os.path.exists(style_path):
        with open(style_path, 'r', encoding='utf-8') as f:
            return f.read()
    return ""


class playWindow(QWidget):
    sig_hot_key = pyqtSignal(str)

    def __init__(self, parent=None):
        super(playWindow, self).__init__(parent)

        # 创建自动演奏线程
        # PlayThread.__init__ 内部会调用 read_configure()
        self.playThread = PlayThread()

        # 存储原始文件列表
        self.allFileList = []
        self.fileList = []

        # 当前播放的文件和总时长
        self.current_midi_file = None
        self.total_duration = 0
        self.current_time = 0
        self.is_dragging = False
        self.is_paused = False
        self.pause_time = 0

        # 使用核心配置中的 MIDI 目录，而不是写死 midi/
        self.midi_path = core.get_midi_directory()

        # 创建文件系统监控器
        self.file_watcher = QFileSystemWatcher()
        if os.path.exists(self.midi_path):
            self.file_watcher.addPath(self.midi_path)
            self.file_watcher.directoryChanged.connect(self.on_directory_changed)

        # 创建定时器更新进度
        self.progress_timer = QTimer()
        self.progress_timer.timeout.connect(self.update_progress)
        self.progress_timer.setInterval(100)

        # --------- 设置全局快捷键 ---------
        self.sig_hot_key.connect(self.mkey_press_event)

        # Ctrl+Shift+G 停止
        self.hk_stop = SystemHotkey()
        try:
            self.hk_stop.register(
                ('control', 'shift', 'g'),
                callback=lambda x: self.send_key_event("stop")
            )
        except InvalidKeyError as e:
            QMessageBox(QMessageBox.Warning, '警告', '热键设置失败').exec_()
            print(e)
        except SystemRegisterError as e:
            QMessageBox(QMessageBox.Warning, '警告', '热键设置冲突').exec_()
            print(e)

        # 额外同步命令行版的 F12 紧急停止热键
        self.hk_stop_f12 = SystemHotkey()
        try:
            self.hk_stop_f12.register(
                ('f12',),
                callback=lambda x: self.send_key_event("stop")
            )
        except (InvalidKeyError, SystemRegisterError) as e:
            print('F12 热键注册失败，可继续使用 Ctrl+Shift+G 停止：', e)
            self.hk_stop_f12 = None

        # ESC 退出工具
        QShortcut(QKeySequence("Escape"), self, self.stop_tool)

        # 设置图形界面
        self.setup_ui()

    def setup_custom_title_bar(self):
        self.titleBar = QWidget()
        self.titleBar.setObjectName("titleBar")
        self.titleBar.setFixedHeight(40)

        layout = QHBoxLayout(self.titleBar)
        layout.setContentsMargins(15, 0, 10, 0)
        layout.setSpacing(10)

        iconLabel = QLabel()
        iconLabel.setPixmap(QIcon('icon.ico').pixmap(20, 20))
        layout.addWidget(iconLabel)

        titleLabel = QLabel("疯物之诗琴")
        titleLabel.setObjectName("windowTitle")
        layout.addWidget(titleLabel)

        layout.addStretch()

        self.btnMin = QPushButton()
        self.btnMin.setObjectName("btnMin")
        self.btnMin.setIcon(qta.icon('fa5s.minus', color='#5c5c5c'))
        self.btnMin.setFixedSize(30, 30)
        self.btnMin.clicked.connect(self.showMinimized)
        layout.addWidget(self.btnMin)

        self.btnClose = QPushButton()
        self.btnClose.setObjectName("btnClose")
        self.btnClose.setIcon(qta.icon('fa5s.times', color='#5c5c5c'))
        self.btnClose.setFixedSize(30, 30)
        self.btnClose.clicked.connect(self.close)
        layout.addWidget(self.btnClose)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.titleBar.geometry().contains(event.pos()):
                self.is_dragging = True
                self.drag_position = event.globalPos() - self.frameGeometry().topLeft()
                event.accept()

    def mouseMoveEvent(self, event):
        if self.is_dragging and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        self.is_dragging = False

    def setup_ui(self):
        self.setWindowTitle("疯物之诗琴")
        self.setWindowIcon(QIcon('icon.ico'))
        self.setFixedSize(QSize(960, 540))
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("mainWindow")

        self.rootLayout = QVBoxLayout()
        self.rootLayout.setContentsMargins(0, 0, 0, 0)
        self.rootLayout.setSpacing(0)
        self.setLayout(self.rootLayout)

        self.setup_custom_title_bar()
        self.rootLayout.addWidget(self.titleBar)

        self.contentWidget = QWidget()
        self.contentWidget.setObjectName("contentWidget")
        self.rootLayout.addWidget(self.contentWidget)

        self.mainLayout = QHBoxLayout(self.contentWidget)
        self.mainLayout.setContentsMargins(20, 20, 20, 20)
        self.mainLayout.setSpacing(20)

        # ========== 左侧区域 ==========
        self.leftWidget = QWidget()
        self.leftWidget.setObjectName("leftWidget")
        self.leftLayout = QVBoxLayout(self.leftWidget)
        self.leftLayout.setContentsMargins(0, 0, 0, 0)
        self.leftLayout.setSpacing(10)

        self.searchLayout = QHBoxLayout()
        self.searchLabel = QLabel()
        self.searchLabel.setPixmap(qta.icon('fa5s.search', color='#4A90D9').pixmap(16, 16))
        self.searchInput = QLineEdit()
        self.searchInput.setPlaceholderText('搜索曲目...')
        self.searchInput.textChanged.connect(self.on_search_text_changed)
        self.searchInput.setMinimumHeight(40)
        self.searchLayout.addWidget(self.searchLabel)
        self.searchLayout.addWidget(self.searchInput)

        self.playList = QListWidget()
        self.reload_file_list()

        self.leftLayout.addLayout(self.searchLayout)
        self.leftLayout.addWidget(self.playList)

        # ========== 右侧区域 ==========
        self.rightWidget = QWidget()
        self.rightWidget.setObjectName("rightWidget")
        self.rightLayout = QVBoxLayout(self.rightWidget)
        self.rightLayout.setContentsMargins(0, 0, 0, 0)
        self.rightLayout.setSpacing(20)

        self.titleLabel = QLabel('🎵 疯物之诗琴')
        self.titleLabel.setObjectName("titleLabel")
        self.titleLabel.setAlignment(Qt.AlignCenter)

        self.msgLabel = QLabel('🎹 双击列表选项开始演奏\nEsc 退出程序 | Ctrl+Shift+G / F12 停止演奏')
        self.msgLabel.setObjectName("msgLabel")
        self.msgLabel.setAlignment(Qt.AlignCenter)
        self.msgLabel.setWordWrap(True)

        self.controlFrame = QFrame()
        self.controlFrame.setObjectName("controlFrame")
        self.controlFrameLayout = QVBoxLayout(self.controlFrame)
        self.controlFrameLayout.setContentsMargins(20, 20, 20, 20)
        self.controlFrameLayout.setSpacing(15)

        # 乐器模式选择
        self.modeLayout = QHBoxLayout()
        self.modeLabel = QLabel('🎸 乐器模式：')
        self.modeLabel.setObjectName("modeLabel")
        self.modeComboBox = QComboBox()
        self.modeComboBox.addItem('🎻 诗琴模式 (21键，无黑键)')
        self.modeComboBox.addItem('🎹 钢琴模式 (36键，有黑键)')
        self.modeComboBox.setCurrentIndex(core.configure.get("instrument_mode", 0))
        self.modeComboBox.setMinimumHeight(35)
        self.modeComboBox.setCursor(Qt.PointingHandCursor)
        self.modeComboBox.currentIndexChanged.connect(self.on_mode_changed)
        self.modeLayout.addWidget(self.modeLabel)
        self.modeLayout.addWidget(self.modeComboBox, 1)

        # 按钮行
        self.controlLayout = QHBoxLayout()
        self.controlLayout.setSpacing(20)

        self.playPauseButton = QPushButton(' 播放')
        self.playPauseButton.setObjectName("playPauseButton")
        self.playPauseButton.setIcon(qta.icon('fa5s.play', color='white'))
        self.playPauseButton.setIconSize(QSize(16, 16))
        self.playPauseButton.setMinimumHeight(45)
        self.playPauseButton.setCursor(Qt.PointingHandCursor)

        self.stopButton = QPushButton(' 停止')
        self.stopButton.setObjectName("stopButton")
        self.stopButton.setIcon(qta.icon('fa5s.stop', color='white'))
        self.stopButton.setIconSize(QSize(16, 16))
        self.stopButton.setMinimumHeight(45)
        self.stopButton.setCursor(Qt.PointingHandCursor)

        self.playPauseButton.clicked.connect(self.on_play_pause_button_clicked)
        self.stopButton.clicked.connect(self.on_stop_button_clicked)

        self.controlLayout.addWidget(self.playPauseButton)
        self.controlLayout.addWidget(self.stopButton)

        # 进度条区域
        self.progressLayout = QVBoxLayout()
        self.progressLayout.setSpacing(8)

        self.timeLayout = QHBoxLayout()
        self.currentTimeLabel = QLabel('00:00')
        self.currentTimeLabel.setObjectName("timeLabel")
        self.totalTimeLabel = QLabel('00:00')
        self.totalTimeLabel.setObjectName("timeLabel")
        self.timeLayout.addWidget(self.currentTimeLabel)
        self.timeLayout.addStretch()
        self.timeLayout.addWidget(self.totalTimeLabel)

        self.progressSlider = QSlider(Qt.Horizontal)
        self.progressSlider.setMinimum(0)
        self.progressSlider.setMaximum(1000)
        self.progressSlider.setValue(0)
        self.progressSlider.setMinimumHeight(25)
        self.progressSlider.setCursor(Qt.PointingHandCursor)
        self.progressSlider.sliderPressed.connect(self.on_slider_pressed)
        self.progressSlider.sliderReleased.connect(self.on_slider_released)
        self.progressSlider.sliderMoved.connect(self.on_slider_moved)

        self.progressLayout.addLayout(self.timeLayout)
        self.progressLayout.addWidget(self.progressSlider)

        self.controlFrameLayout.addLayout(self.modeLayout)
        self.controlFrameLayout.addLayout(self.controlLayout)
        self.controlFrameLayout.addLayout(self.progressLayout)

        self.playStatus = QLabel('✨ 请选择一首音乐开始演奏')
        self.playStatus.setObjectName("playStatus")
        self.playStatus.setAlignment(Qt.AlignCenter)
        self.playStatus.setMinimumHeight(40)
        self.playStatus.setWordWrap(True)

        self.rightLayout.addStretch()
        self.rightLayout.addWidget(self.titleLabel)
        self.rightLayout.addWidget(self.msgLabel)
        self.rightLayout.addStretch()
        self.rightLayout.addWidget(self.controlFrame)
        self.rightLayout.addStretch()
        self.rightLayout.addWidget(self.playStatus)
        self.rightLayout.addStretch()

        self.mainLayout.addWidget(self.leftWidget, 4)
        self.mainLayout.addWidget(self.rightWidget, 6)

        self.playList.itemClicked.connect(self.play_item_clicked)
        self.playList.doubleClicked.connect(self.on_list_double_clicked)
        self.playThread.playSignal.connect(self.show_stop_play)
        self.playThread.progressSignal.connect(self.on_play_progress)

    def play_item_clicked(self, item):
        print('你选择了：' + item.text())
        self.playStatus.setText('✨ 已选择：' + item.text())

    def mkey_press_event(self, i_str):
        print("按下的按键是%s" % (i_str,))
        self.stop_play_thread()

    def send_key_event(self, i_str):
        self.sig_hot_key.emit(i_str)

    def on_list_double_clicked(self, index):
        row = index.row()
        if row < 0 or row >= len(self.fileList):
            return
        selected_file = self.fileList[row]
        self.current_midi_file = os.path.join(self.midi_path, selected_file)
        self.is_paused = False
        self.pause_time = 0
        self.play_midi_from_position(0)

    def on_play_pause_button_clicked(self):
        if self.playThread.isRunning():
            self.pause_play()
        else:
            if self.is_paused and self.current_midi_file:
                self.resume_play()
            elif self.playList.currentRow() >= 0:
                row = self.playList.currentRow()
                if row < len(self.fileList):
                    selected_file = self.fileList[row]
                    self.current_midi_file = os.path.join(self.midi_path, selected_file)
                    self.is_paused = False
                    self.play_midi_from_position(0)
            else:
                QMessageBox(QMessageBox.Warning, '提示', '请先选择一首歌曲').exec_()

    def on_stop_button_clicked(self):
        self.is_paused = False
        self.pause_time = 0
        self.current_time = 0
        self.stop_play_thread()
        self.progressSlider.setValue(0)
        self.currentTimeLabel.setText('00:00')

    def on_mode_changed(self, index):
        if self.playThread.isRunning():
            self.stop_play_thread()

        core.switch_instrument_mode(index)
        core.configure["instrument_mode"] = index
        core.save_configure()

        mode_names = ['诗琴模式 (21键，无黑键)', '钢琴模式 (36键，有黑键)']
        self.playStatus.setText(f'🔄 已切换到{mode_names[index]}')

        if index == 0:
            self.msgLabel.setText(
                '🎻 诗琴模式：21键白键\n'
                '低音(Z-M) 中音(A-J) 高音(Q-U)\n'
                '黑键将用邻近白键代替\n'
                'Esc 退出 | Ctrl+Shift+G / F12 停止'
            )
        else:
            self.msgLabel.setText(
                '🎹 钢琴模式：36键含黑键\n'
                '支持完整半音阶演奏\n'
                '适合非C调曲目\n'
                'Esc 退出 | Ctrl+Shift+G / F12 停止'
            )

    def pause_play(self):
        if self.playThread.isRunning():
            self.is_paused = True
            self.pause_time = self.current_time
            self.stop_play_thread()
            self.playPauseButton.setText('▶ 继续')
            self.playStatus.setText('⏸️ 已暂停')
            self.progress_timer.stop()

    def resume_play(self):
        if self.is_paused and self.current_midi_file:
            self.is_paused = False
            self.play_midi_from_position(self.pause_time)

    def _wait_thread_stop(self, timeout=2000):
        if self.playThread.isRunning():
            self.playThread.stop_play()
            self.progress_timer.stop()
            if not self.playThread.wait(timeout):
                # 极端情况下兜底，正常不应该走到这里
                self.playThread.terminate()
                self.playThread.wait()

    def play_midi_from_position(self, start_time):
        if self.playThread.isRunning():
            self._wait_thread_stop()

        if not self.current_midi_file:
            return

        try:
            midi = mido.MidiFile(self.current_midi_file)
            self.total_duration = midi.length
            self.totalTimeLabel.setText(self.format_time(self.total_duration))
            self.progressSlider.setMaximum(int(self.total_duration * 10))
        except Exception:
            self.total_duration = 300

        file_name = os.path.basename(self.current_midi_file)
        print(f'开始演奏：{file_name}，从第{start_time:.1f}秒开始')

        if start_time > 0:
            self.playStatus.setText(f'🎵 演奏中：{file_name} (从{start_time:.1f}秒)')
        else:
            self.playStatus.setText('🎵 演奏中：' + file_name)

        self.playThread.set_file_path(self.current_midi_file)
        self.playThread.set_start_time(start_time)
        self.current_time = start_time
        self.is_paused = False
        self.playThread.start()
        self.progress_timer.start()
        self.playPauseButton.setText('⏸ 暂停')

    def show_stop_play(self, msg):
        # 暂停时核心也可能发“停止演奏”，不要覆盖暂停提示
        if self.is_paused and '停止' in msg:
            return

        self.playStatus.setText('✅ ' + msg)

        if '结束' in msg or '停止' in msg:
            self.progress_timer.stop()
            self.playPauseButton.setText('▶ 播放')
            if '结束' in msg:
                self.is_paused = False

    def stop_play_thread(self):
        if not self.is_paused:
            self.playStatus.setText('⏹️ 已停止演奏')

        self.playThread.stop_play()
        self.progress_timer.stop()
        self.playPauseButton.setText('▶ 播放')
        self._wait_thread_stop()
        return

    def format_time(self, seconds):
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f'{minutes:02d}:{secs:02d}'

    def update_progress(self):
        if not self.is_dragging and self.playThread.isRunning() and not self.is_paused:
            self.current_time += 0.1
            if self.current_time > self.total_duration:
                self.current_time = self.total_duration
                self.on_stop_button_clicked()
            self.currentTimeLabel.setText(self.format_time(self.current_time))
            self.progressSlider.setValue(int(self.current_time * 10))

    def on_play_progress(self, current_time):
        self.current_time = current_time
        if not self.is_dragging:
            self.currentTimeLabel.setText(self.format_time(current_time))
            self.progressSlider.setValue(int(current_time * 10))

    def on_slider_pressed(self):
        self.is_dragging = True

    def on_slider_released(self):
        self.is_dragging = False
        new_time = self.progressSlider.value() / 10.0
        self.current_time = new_time
        if self.playThread.isRunning():
            self.play_midi_from_position(new_time)

    def on_slider_moved(self, value):
        if self.is_dragging:
            time_pos = value / 10.0
            self.currentTimeLabel.setText(self.format_time(time_pos))

    def reload_file_list(self):
        try:
            all_files = os.listdir(self.midi_path)
            self.allFileList = [
                f for f in all_files
                if f.lower().endswith(('.mid', '.midi'))
            ]
            self.apply_search_filter()
        except FileNotFoundError as e:
            QMessageBox(QMessageBox.Warning, '警告', '没有找到midi文件夹').exec_()
            print(e)
            self.allFileList = []
            self.fileList = []

    def on_directory_changed(self, path):
        print(f'检测到文件夹变化: {path}')
        current_playing = None
        if self.playThread.isRunning():
            current_row = self.playList.currentRow()
            if current_row >= 0 and current_row < len(self.fileList):
                current_playing = self.fileList[current_row]

        self.reload_file_list()

        if current_playing and current_playing in self.fileList:
            index = self.fileList.index(current_playing)
            self.playList.setCurrentRow(index)

    def apply_search_filter(self):
        search_text = self.searchInput.text() if hasattr(self, 'searchInput') else ''

        if search_text:
            self.fileList = [
                f for f in self.allFileList
                if search_text.lower() in f.lower()
            ]
        else:
            self.fileList = self.allFileList.copy()

        self.playList.clear()
        self.playList.addItems(self.fileList)

        if hasattr(self, 'msgLabel'):
            if search_text:
                self.msgLabel.setText(
                    '🎹 双击列表选项开始演奏\n'
                    'Esc 退出程序 | Ctrl+Shift+G / F12 停止演奏\n'
                    '🔍 搜索到 %d 条曲目（共 %d 条）' % (
                        len(self.fileList), len(self.allFileList)
                    )
                )
            else:
                self.msgLabel.setText(
                    '🎹 双击列表选项开始演奏\n'
                    'Esc 退出程序 | Ctrl+Shift+G / F12 停止演奏\n'
                    '📂 共 %d 条曲目' % len(self.fileList)
                )

    def on_search_text_changed(self, text):
        self.apply_search_filter()

    def stop_tool(self):
        self.stop_play_thread()
        time.sleep(0.1)

        if self.file_watcher and self.midi_path:
            try:
                self.file_watcher.removePath(self.midi_path)
            except Exception:
                pass

        try:
            self.hk_stop.unregister(('control', 'shift', 'g'))
        except UnregisterError as e:
            print('Ctrl+Shift+G 热键注销失败:', e)

        if getattr(self, 'hk_stop_f12', None):
            try:
                self.hk_stop_f12.unregister(('f12',))
            except Exception as e:
                print('F12 热键注销失败:', e)

        QCoreApplication.instance().quit()
        print('退出了应用！！！')


def main():
    app = QApplication(sys.argv)

    stylesheet = load_stylesheet()
    if stylesheet:
        app.setStyleSheet(stylesheet)

    mainWindow = playWindow()
    mainWindow.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    if is_admin():
        main()
    else:
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, __file__, None, 1
        )