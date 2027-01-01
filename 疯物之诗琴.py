#!/usr/bin/env python3
# coding=utf-8
import mido
import ctypes
import win32api
import time
import json
import os
import sys
import threading
from PyQt5.QtCore import QThread, pyqtSignal

# ==================== 诗琴模式 (21键，无黑键) ====================
key_lyre = ["z", "x", "c", "v", "b", "n", "m",
            "a", "s", "d", "f", "g", "h", "j",
            "q", "w", "e", "r", "t", "y", "u"]

vk_lyre = {"z": 0x2c, "x": 0x2d, "c": 0x2e, "v": 0x2f, "b": 0x30, "n": 0x31, "m": 0x32,
           "a": 0x1e, "s": 0x1f, "d": 0x20, "f": 0x21, "g": 0x22, "h": 0x23, "j": 0x24,
           "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14, "y": 0x15, "u": 0x16}

note_lyre = [0, 2, 4, 5, 7, 9, 11,
             12, 14, 16, 17, 19, 21, 23,
             24, 26, 28, 29, 31, 33, 35]


def octave_start_midi(octave_name):
    """
    输入 C 后的数字，返回该八度起始 MIDI。
    标准 MIDI：C4 = 60
    输入 3 -> C3 = 48 -> 范围 C3-B5 (MIDI 48-83)
    """
    return (int(octave_name) + 1) * 12


# ==================== 钢琴模式 (36键，有黑键) ====================
key_piano = [
    ",", "l", ".", ";", "/", "i", "9", "o", "0", "p", "-", "[",
    "z", "s", "x", "d", "c", "v", "g", "b", "h", "n", "j", "m",
    "q", "2", "w", "3", "e", "r", "5", "t", "6", "y", "7", "u"
]

vk_piano = {
    ",": 0x33, ".": 0x34, "/": 0x35, "i": 0x17, "o": 0x18, "p": 0x19, "[": 0x1a,
    "l": 0x26, ";": 0x27, "9": 0x0a, "0": 0x0b, "-": 0x0c,
    "z": 0x2c, "x": 0x2d, "c": 0x2e, "v": 0x2f, "b": 0x30, "n": 0x31, "m": 0x32,
    "s": 0x1f, "d": 0x20, "g": 0x22, "h": 0x23, "j": 0x24,
    "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14, "y": 0x15, "u": 0x16,
    "2": 0x03, "3": 0x04, "5": 0x06, "6": 0x07, "7": 0x08
}

note_piano = [
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11,
    12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23,
    24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35
]

PIANO_RANGE = 36

# ==================== 当前映射 ====================
key = key_lyre.copy()
vk = vk_lyre.copy()
note = note_lyre.copy()

pressed_key = set()
configure = {}

# 默认 C3-B5
note_map = {
    note_lyre[i] + octave_start_midi(3): key_lyre[i]
    for i in range(len(note_lyre))
}

# 修复：可重入锁，避免 read_configure -> save_configure 死锁
_pressed_key_lock = threading.Lock()
_note_map_lock = threading.Lock()
_configure_lock = threading.RLock()

# ==================== 调式识别 ====================
KEY_SIGNATURES = {
    "C": 0,
    "G": 1,
    "D": 2,
    "A": 3,
    "E": 4,
    "B": 5,
    "F#": 6,
    "F": -1,
    "Bb": -2,
    "Eb": -3,
    "Ab": -4,
    "Db": -5,
    "Gb": -6,
}

KEY_ROOT_OFFSET = {
    "C": 0, "G": 7, "D": 2, "A": 9, "E": 4, "B": 11, "F#": 6,
    "F": 5, "Bb": 10, "Eb": 3, "Ab": 8, "Db": 1, "Gb": 6
}

configure_attr = {
    "instrument_mode": {
        "set_tip": "选择乐器模式",
        "get_tip": "乐器模式",
        "default": 0,
        "mode": "option",
        "option": [
            "诗琴模式 (21键，无黑键)",
            "钢琴模式 (36键，有黑键)"
        ]
    },
    "lowest_pitch_name": {
        "set_tip": "游戏仅支持演奏三个八度，请设定最低八度的音名（输入C后的数字，如输入4则演奏C4-B6，直接回车则程序按照不同乐谱自动判断）",
        "get_tip": "最低八度的音名",
        "default": -1,
        "mode": "int"
    },
    "auto_transpose": {
        "set_tip": "是否自动将其他调转换为C调（钢琴模式下建议关闭）",
        "get_tip": "自动转调到C调",
        "default": 1,
        "mode": "option",
        "option": [
            "不转换（只适合C调曲子）",
            "自动转换到C调"
        ]
    },
    "below_limit": {
        "set_tip": "当乐谱出现低于最低八度的音符时",
        "get_tip": "出现低于最低八度的音符",
        "default": 2,
        "mode": "option",
        "option": [
            "不演奏",
            "上升一个八度演奏",
            "升高八度直到可以演奏"
        ]
    },
    "above_limit": {
        "set_tip": "当乐谱出现高于最高八度的音符时",
        "get_tip": "出现高于最高八度的音符",
        "default": 2,
        "mode": "option",
        "option": [
            "不演奏",
            "降低一个八度演奏",
            "降低八度直到可以演奏"
        ]
    },
    "black_key_1": {
        "set_tip": "游戏不支持演奏黑键，当乐谱第一个八度（多为和弦部分）出现钢琴黑键时",
        "get_tip": "乐谱第一个八度出现钢琴黑键",
        "default": 0,
        "mode": "option",
        "option": [
            "不演奏",
            "降低一个半音演奏",
            "升高一个半音演奏",
            "同时演奏上一个半音和下一个半音"
        ]
    },
    "black_key_2": {
        "set_tip": "游戏不支持演奏黑键，当乐谱第二个八度（和弦或主旋律部分）出现钢琴黑键时",
        "get_tip": "乐谱第二个八度出现钢琴黑键",
        "default": 3,
        "mode": "option",
        "option": [
            "不演奏",
            "降低一个半音演奏",
            "升高一个半音演奏",
            "同时演奏上一个半音和下一个半音"
        ]
    },
    "black_key_3": {
        "set_tip": "游戏不支持演奏黑键，当乐谱第三个八度（多为主旋律部分）出现钢琴黑键时",
        "get_tip": "乐谱第三个八度出现钢琴黑键",
        "default": 3,
        "mode": "option",
        "option": [
            "不演奏",
            "降低一个半音演奏",
            "升高一个半音演奏",
            "同时演奏上一个半音和下一个半音"
        ]
    },
    "midi_directory": {
        "set_tip": "设置MIDI文件所在目录（相对路径或绝对路径）",
        "get_tip": "MIDI文件目录",
        "default": "midi",
        "mode": "string"
    }
}

DEFAULT_MIDI_DIR = "midi"


def get_midi_directory():
    with _configure_lock:
        midi_dir = configure.get("midi_directory", DEFAULT_MIDI_DIR)
    if not midi_dir.endswith(os.sep) and not midi_dir.endswith("/"):
        midi_dir = midi_dir + os.sep
    return midi_dir


def get_instrument_tables(mode):
    if mode == 0:
        return key_lyre, vk_lyre, note_lyre
    return key_piano, vk_piano, note_piano


def _fold_note_to_range(n, min_key, max_key, below_limit, above_limit):
    if n < min_key and below_limit == 0:
        return None
    if n > max_key and above_limit == 0:
        return None

    while n < min_key and below_limit > 0:
        n += 12
        if below_limit == 1:
            break

    while n > max_key and above_limit > 0:
        n -= 12
        if above_limit == 1:
            break

    if n < min_key or n > max_key:
        return None
    return n


def resolve_playable_notes(
    n,
    note_map_keys,
    instrument_mode,
    below_limit,
    above_limit,
    black_key_1,
    black_key_2,
    black_key_3
):
    if not note_map_keys:
        return []

    min_key = note_map_keys[0]
    max_key = note_map_keys[-1]

    n = _fold_note_to_range(n, min_key, max_key, below_limit, above_limit)
    if n is None:
        return []

    white_set = set(note_map_keys)

    # 钢琴模式直接支持黑键
    if instrument_mode == 1:
        return [n] if n in white_set else []

    # 诗琴模式白键直接演奏
    if n in white_set:
        return [n]

    # 诗琴模式黑键处理
    octave_index = (n - min_key) // 12
    if octave_index < 0:
        octave_index = 0
    elif octave_index > 2:
        octave_index = 2

    if octave_index == 0:
        black_choice = black_key_1
    elif octave_index == 1:
        black_choice = black_key_2
    else:
        black_choice = black_key_3

    if black_choice == 0:
        return []

    lower = n - 1 if (n - 1) in white_set else None
    upper = n + 1 if (n + 1) in white_set else None

    if black_choice == 1:
        return [lower] if lower is not None else []
    if black_choice == 2:
        return [upper] if upper is not None else []
    if black_choice == 3:
        result = []
        if lower is not None:
            result.append(lower)
        if upper is not None:
            result.append(upper)
        return result

    return []


def switch_instrument_mode(mode):
    global key, vk, note, note_map

    if mode == 0:
        key[:] = key_lyre
        vk.clear()
        vk.update(vk_lyre)
        note[:] = note_lyre

        start_midi = octave_start_midi(3)
        with _note_map_lock:
            note_map = {
                note_lyre[i] + start_midi: key_lyre[i]
                for i in range(len(note_lyre))
            }
        print("已切换到诗琴模式 (21键，无黑键)")

    elif mode == 1:
        key[:] = key_piano
        vk.clear()
        vk.update(vk_piano)
        note[:] = note_piano

        start_midi = octave_start_midi(3)
        with _note_map_lock:
            note_map = {
                note_piano[i] + start_midi: key_piano[i]
                for i in range(len(note_piano))
            }
        print("已切换到钢琴模式 (36键，有黑键)")

    else:
        raise ValueError("未知乐器模式: %s" % mode)

    return mode


def is_piano_mode():
    with _configure_lock:
        return configure.get("instrument_mode", 0) == 1


def detect_key_signature(tracks):
    note_count = {i: 0 for i in range(12)}

    for track in tracks:
        for msg in track:
            if msg.type == 'note_on' and getattr(msg, 'velocity', 0) > 0:
                note_class = msg.note % 12
                note_count[note_class] += 1

    best_key = "C"
    best_score = 0
    c_major_scale = [0, 2, 4, 5, 7, 9, 11]

    for key_name, root_offset in KEY_ROOT_OFFSET.items():
        score = 0
        key_scale = [(n + root_offset) % 12 for n in c_major_scale]

        for note_class in key_scale:
            score += note_count[note_class]

        tonic = root_offset % 12
        dominant = (root_offset + 7) % 12
        score += note_count[tonic] * 2
        score += note_count[dominant] * 1.5

        if score > best_score:
            best_score = score
            best_key = key_name

    print(f"检测到的调式: {best_key}")
    return best_key


def transpose_to_c(midi_note, from_key):
    if from_key == "C":
        return midi_note
    offset = KEY_ROOT_OFFSET[from_key]
    return midi_note - offset


def read_configure():
    global configure

    config_path = "configure.json"
    exists = os.path.exists(config_path)
    need_save = False

    if exists:
        try:
            with open(config_path, encoding="utf-8") as file:
                configure = json.loads(file.read())
            if not isinstance(configure, dict):
                configure = {}
                need_save = True
        except Exception:
            configure = {}
            need_save = True

        for conf_key, attr in configure_attr.items():
            if conf_key not in configure:
                configure[conf_key] = attr["default"]
                need_save = True
    else:
        configure = {}
        need_save = True

    if not exists:
        print("配置文件不存在")
        set_configure()
        save_configure()
    elif need_save:
        save_configure()

    with _configure_lock:
        instrument_mode = configure.get("instrument_mode", 0)

    switch_instrument_mode(instrument_mode)

    print_split_line()
    print("当前配置：")

    with _configure_lock:
        config_items = list(configure.items())

    for conf_key, conf_value in config_items:
        if conf_key not in configure_attr:
            continue

        conf = configure_attr[conf_key]
        if conf["mode"] == "int":
            print(conf["get_tip"] + "：" + str(conf_value))
        elif conf["mode"] == "option":
            if isinstance(conf_value, int) and 0 <= conf_value < len(conf["option"]):
                text = conf["option"][conf_value]
            else:
                text = str(conf_value)
            print(conf["get_tip"] + "：" + text)
        elif conf["mode"] == "string":
            print(conf["get_tip"] + "：" + str(conf_value))

    print_split_line()


def save_configure():
    with _configure_lock:
        text = json.dumps(configure, ensure_ascii=False, indent=4)
        with open("configure.json", "w", encoding="utf-8") as file:
            file.write(text)
    print("配置文件已保存")


def set_configure():
    print_split_line()
    print("创建新配置：")
    for conf_key in configure_attr.keys():
        try:
            while True:
                print()
                conf = configure_attr[conf_key]
                if conf["mode"] == "int":
                    print(conf["set_tip"])
                    value = input("请输入（整数或置空）：")
                    if value.isdigit() or (value.startswith('-') and value[1:].isdigit()):
                        configure[conf_key] = int(value)
                        break
                    elif value == "":
                        configure[conf_key] = conf["default"]
                        break
                    else:
                        print("格式错误，请重新输入")
                elif conf["mode"] == "option":
                    print(conf["set_tip"] + "（直接回车则为选项" + str(conf["default"]) + "）")
                    print("\n".join([
                        str(index) + "：" + conf["option"][index]
                        for index in range(len(conf["option"]))
                    ]))
                    value = input("请输入（选项的序号或置空）：")
                    if value.isdigit() and int(value) < len(conf["option"]):
                        configure[conf_key] = int(value)
                        break
                    elif value == "":
                        configure[conf_key] = conf["default"]
                        break
                    else:
                        print("格式错误，请重新输入")
                elif conf["mode"] == "string":
                    print(conf["set_tip"] + f"（直接回车使用默认值：{conf['default']}）")
                    value = input("请输入：")
                    if value == "":
                        configure[conf_key] = conf["default"]
                    else:
                        configure[conf_key] = value
                    break
        except RuntimeError:
            print("ERR")


def get_base_note(bn_tracks):
    note_count = {i: 0 for i in range(0, 9)}
    octaves = []
    min_note = 127
    max_note = 0

    for bn_track in bn_tracks:
        for bn_msg in bn_track:
            if bn_msg.type == "note_on" and getattr(bn_msg, "velocity", 0) > 0:
                note_num = bn_msg.note
                octave = note_num // 12 - 1

                if 0 <= octave < 9:
                    note_count[octave] += 1
                    octaves.append(octave)

                min_note = min(min_note, note_num)
                max_note = max(max_note, note_num)

    if min_note <= max_note:
        note_names = ['C', 'C#', 'D', 'D#', 'E', 'F',
                      'F#', 'G', 'G#', 'A', 'A#', 'B']
        min_name = note_names[min_note % 12] + str(min_note // 12 - 1)
        max_name = note_names[max_note % 12] + str(max_note // 12 - 1)
        print(f"MIDI文件音域: {min_name} (MIDI {min_note}) - {max_name} (MIDI {max_note})")
        print(f"跨越约 {(max_note - min_note) // 12 + 1} 个八度")

    if not octaves:
        base_note = 3
    else:
        window_scores = []
        for start_octave in range(0, 7):
            score = sum(note_count.get(start_octave + i, 0) for i in range(3))
            window_scores.append(score)

        best_score = max(window_scores)
        candidates = [
            i for i, score in enumerate(window_scores)
            if score == best_score
        ]

        octaves.sort()
        median_octave = octaves[len(octaves) // 2]
        target_start = max(0, min(6, median_octave - 1))

        best_window = min(candidates, key=lambda i: abs(i - target_start))
        base_note = best_window

    start_midi = octave_start_midi(base_note)
    print(f"选择最低八度 C{base_note}，映射范围: MIDI {start_midi}-{start_midi + 35}")
    return base_note


def get_note(n):
    with _note_map_lock:
        current_map = dict(note_map)

    if not current_map:
        return []

    note_map_keys = sorted(current_map.keys())

    with _configure_lock:
        instrument_mode = configure.get("instrument_mode", 0)
        below_limit = configure.get("below_limit", 2)
        above_limit = configure.get("above_limit", 2)
        black_key_1 = configure.get("black_key_1", 0)
        black_key_2 = configure.get("black_key_2", 3)
        black_key_3 = configure.get("black_key_3", 3)

    return resolve_playable_notes(
        n,
        note_map_keys,
        instrument_mode,
        below_limit,
        above_limit,
        black_key_1,
        black_key_2,
        black_key_3
    )


def print_split_line():
    print("_" * 50)


# ==================== Windows 键盘控制 ====================
PUL = ctypes.POINTER(ctypes.c_ulong)
SendInput = ctypes.windll.user32.SendInput


class KeyBdInput(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]


class HardwareInput(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong),
                ("wParamL", ctypes.c_short),
                ("wParamH", ctypes.c_ushort)]


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]


class Input_I(ctypes.Union):
    _fields_ = [("ki", KeyBdInput),
                ("mi", MouseInput),
                ("hi", HardwareInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong),
                ("ii", Input_I)]


class PlayThread(QThread):
    playSignal = pyqtSignal(str)
    progressSignal = pyqtSignal(float)
    file_path = None
    start_time = 0

    def __init__(self, parent=None):
        super(PlayThread, self).__init__(parent)
        self.playFlag = False
        self._stop_event = threading.Event()
        read_configure()

    def stop_play(self):
        self.playFlag = False
        self._stop_event.set()
        release_all_keys()

    def set_file_path(self, file_path):
        self.file_path = file_path

    def set_start_time(self, start_time):
        self.start_time = start_time

    def _interruptible_sleep(self, seconds):
        if seconds <= 0:
            return self.playFlag
        interrupted = self._stop_event.wait(timeout=seconds)
        return not interrupted and self.playFlag

    def run(self):
        self.playFlag = True
        self._stop_event.clear()
        global note_map

        try:
            midi = mido.MidiFile(self.file_path)
        except Exception as e:
            self.playSignal.emit(f"打开MIDI失败: {e}")
            self.playFlag = False
            return

        print_split_line()
        tracks = midi.tracks

        with _configure_lock:
            auto_transpose = configure.get("auto_transpose", 1)
            lowest_pitch_name = configure.get("lowest_pitch_name", -1)
            local_instrument_mode = configure.get("instrument_mode", 0)
            local_below_limit = configure.get("below_limit", 2)
            local_above_limit = configure.get("above_limit", 2)
            local_black_key_1 = configure.get("black_key_1", 0)
            local_black_key_2 = configure.get("black_key_2", 3)
            local_black_key_3 = configure.get("black_key_3", 3)

        detected_key = "C"
        if auto_transpose == 1:
            detected_key = detect_key_signature(tracks)
            if detected_key != "C":
                print(f"将从{detected_key}调自动转换到C调")

        base_note = (
            get_base_note(tracks)
            if lowest_pitch_name == -1
            else lowest_pitch_name
        )
        start_midi = octave_start_midi(base_note)

        local_key, local_vk, local_note = get_instrument_tables(local_instrument_mode)
        local_note_map = {
            local_note[i] + start_midi: local_key[i]
            for i in range(len(local_note))
        }

        with _note_map_lock:
            note_map = local_note_map.copy()

        local_note_map_keys = sorted(local_note_map.keys())
        print(f"本次演奏音符映射范围: MIDI {local_note_map_keys[0]} - {local_note_map_keys[-1]}")

        if not self._interruptible_sleep(1):
            self.playSignal.emit('停止演奏！')
            self.playFlag = False
            return

        elapsed_time = 0
        messages_to_play = []
        skip_time = self.start_time

        for msg in midi:
            if elapsed_time < skip_time:
                elapsed_time += msg.time
                if elapsed_time >= skip_time:
                    adjusted_msg = msg.copy()
                    adjusted_msg.time = elapsed_time - skip_time
                    messages_to_play.append(adjusted_msg)
            else:
                messages_to_play.append(msg)

        play_start_time = time.time() - self.start_time
        stopped = False

        for msg in messages_to_play:
            if not self.playFlag:
                self.playSignal.emit('停止演奏！')
                print('停止演奏！')
                stopped = True
                break

            if msg.time > 0:
                if not self._interruptible_sleep(msg.time):
                    self.playSignal.emit('停止演奏！')
                    print('停止演奏！')
                    stopped = True
                    break

            current_play_time = time.time() - play_start_time
            self.progressSignal.emit(current_play_time)

            if msg.type not in ("note_on", "note_off"):
                continue

            is_note_on = (
                msg.type == "note_on"
                and getattr(msg, "velocity", 0) > 0
            )
            is_note_off = (
                msg.type == "note_off"
                or (
                    msg.type == "note_on"
                    and getattr(msg, "velocity", 0) == 0
                )
            )

            if not (is_note_on or is_note_off):
                continue

            original_note = msg.note
            if auto_transpose == 1 and detected_key != "C":
                original_note = transpose_to_c(msg.note, detected_key)

            playable_notes = resolve_playable_notes(
                original_note,
                local_note_map_keys,
                local_instrument_mode,
                local_below_limit,
                local_above_limit,
                local_black_key_1,
                local_black_key_2,
                local_black_key_3
            )

            for playable_note in playable_notes:
                target_key = local_note_map.get(playable_note)
                if target_key is None:
                    continue

                vk_code = local_vk[target_key]

                if is_note_on:
                    with _pressed_key_lock:
                        already_pressed = vk_code in pressed_key
                    if already_pressed:
                        release_key(vk_code)
                    press_key(vk_code)
                else:
                    release_key(vk_code)

        release_all_keys()
        self.playFlag = False

        if not stopped:
            self.playSignal.emit('演奏结束！')


def press_key(hex_key_code):
    global pressed_key
    with _pressed_key_lock:
        pressed_key.add(hex_key_code)
    extra = ctypes.c_ulong(0)
    ii_ = Input_I()
    ii_.ki = KeyBdInput(0, hex_key_code, 0x0008, 0, ctypes.pointer(extra))
    x = Input(ctypes.c_ulong(1), ii_)
    ctypes.windll.user32.SendInput(1, ctypes.pointer(x), ctypes.sizeof(x))


def release_key(hex_key_code):
    global pressed_key
    with _pressed_key_lock:
        pressed_key.discard(hex_key_code)
    extra = ctypes.c_ulong(0)
    ii_ = Input_I()
    ii_.ki = KeyBdInput(0, hex_key_code, 0x0008 | 0x0002, 0, ctypes.pointer(extra))
    x = Input(ctypes.c_ulong(1), ii_)
    ctypes.windll.user32.SendInput(1, ctypes.pointer(x), ctypes.sizeof(x))


def release_all_keys():
    global pressed_key
    with _pressed_key_lock:
        keys_to_release = pressed_key.copy()
    for hex_key_code in keys_to_release:
        release_key(hex_key_code)
    with _pressed_key_lock:
        pressed_key.clear()


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except RuntimeError:
        return False


def main():
    global note_map
    print("疯物之诗琴 - 自动转调版")
    print("世界线变动率：1.2.0.61745723")
    print("新功能：自动将其他调转换为C调")
    print("演奏中按 F12 可紧急停止")

    read_configure()

    stop_event = threading.Event()

    def hotkey_listener():
        was_down = False
        while True:
            # F12 = 0x7B
            down = bool(win32api.GetAsyncKeyState(0x7B) & 0x8000)
            if down and not was_down:
                stop_event.set()
                release_all_keys()
                print("\n[热键] 已触发 F12，停止演奏")
            was_down = down
            time.sleep(0.02)

    threading.Thread(target=hotkey_listener, daemon=True).start()

    while True:
        try:
            midi_dir = get_midi_directory()
            if not os.path.exists(midi_dir):
                print(f"MIDI目录不存在: {midi_dir}")
                print("请在配置中设置正确的MIDI目录，或创建该目录")
                break

            file_list = [
                f for f in os.listdir(midi_dir)
                if f.lower().endswith((".mid", ".midi"))
            ]
            file_list.sort()

            if not file_list:
                print(f"MIDI目录为空: {midi_dir}")
                break

            print("\n选择要打开的文件：")
            for i, filename in enumerate(file_list):
                print(f"{i}、{filename}")

            try:
                index = int(input("请输入文件前数字序号："))
            except ValueError:
                print("序号格式错误")
                continue

            if not (0 <= index < len(file_list)):
                print("序号超出范围")
                continue

            midi_path = os.path.join(midi_dir, file_list[index])
            midi_file = mido.MidiFile(midi_path)
            print_split_line()
            tracks = midi_file.tracks

            with _configure_lock:
                auto_transpose = configure.get("auto_transpose", 1)
                lowest_pitch_name = configure.get("lowest_pitch_name", -1)
                instrument_mode = configure.get("instrument_mode", 0)
                below_limit = configure.get("below_limit", 2)
                above_limit = configure.get("above_limit", 2)
                black_key_1 = configure.get("black_key_1", 0)
                black_key_2 = configure.get("black_key_2", 3)
                black_key_3 = configure.get("black_key_3", 3)

            detected_key = "C"
            if auto_transpose == 1:
                detected_key = detect_key_signature(tracks)
                if detected_key != "C":
                    print(f"检测到{detected_key}调，将自动转换到C调演奏")
                else:
                    print("检测到C调，无需转换")

            base_note = (
                get_base_note(tracks)
                if lowest_pitch_name == -1
                else lowest_pitch_name
            )
            start_midi = octave_start_midi(base_note)

            local_key, local_vk, local_note = get_instrument_tables(instrument_mode)
            with _note_map_lock:
                note_map = {
                    local_note[i] + start_midi: local_key[i]
                    for i in range(len(local_note))
                }
                current_map = note_map.copy()

            current_keys = sorted(current_map.keys())

            stop_event.clear()
            print("1 秒后开始演奏，按 F12 可随时停止...")
            if stop_event.wait(1):
                print("已取消演奏")
                release_all_keys()
                continue

            try:
                for msg in midi_file:
                    if stop_event.is_set():
                        print("已停止演奏")
                        break

                    if msg.time > 0:
                        if stop_event.wait(msg.time):
                            print("已停止演奏")
                            break

                    if msg.type not in ("note_on", "note_off"):
                        continue

                    is_note_on = (
                        msg.type == "note_on"
                        and getattr(msg, "velocity", 0) > 0
                    )
                    is_note_off = (
                        msg.type == "note_off"
                        or (
                            msg.type == "note_on"
                            and getattr(msg, "velocity", 0) == 0
                        )
                    )

                    if not (is_note_on or is_note_off):
                        continue

                    original_note = msg.note
                    if auto_transpose == 1 and detected_key != "C":
                        original_note = transpose_to_c(msg.note, detected_key)

                    playable_notes = resolve_playable_notes(
                        original_note,
                        current_keys,
                        instrument_mode,
                        below_limit,
                        above_limit,
                        black_key_1,
                        black_key_2,
                        black_key_3
                    )

                    for playable_note in playable_notes:
                        target_key = current_map.get(playable_note)
                        if target_key is None:
                            continue

                        vk_code = local_vk[target_key]

                        if is_note_on:
                            with _pressed_key_lock:
                                already_pressed = vk_code in pressed_key
                            if already_pressed:
                                release_key(vk_code)
                            press_key(vk_code)
                        else:
                            release_key(vk_code)

                if not stop_event.is_set():
                    print("演奏结束")
            finally:
                release_all_keys()

        except Exception as e:
            print("错误:" + str(e))
            release_all_keys()


if __name__ == "__main__":
    if is_admin():
        main()
    else:
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, __file__, None, 1
        )