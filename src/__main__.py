#!/usr/bin/python3

import argparse
import errno
import os
import re
import signal
import subprocess
import sys
from collections import deque
from typing import Dict, List, Optional, Tuple


def make_window_sticky_and_top(win_id: int):
    """Configures EWMH atoms to ensure the window floats above all tiles, workspaces, and full-screen windows."""
    try:
        hex_id = hex(win_id)
        subprocess.run(
            ["xprop", "-id", hex_id, "-f", "_NET_WM_DESKTOP", "32c", "-set", "_NET_WM_DESKTOP", "4294967295"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        subprocess.run(
            ["xprop", "-id", hex_id, "-f", "_NET_WM_STATE", "32a", "-set", "_NET_WM_STATE", "_NET_WM_STATE_ABOVE,_NET_WM_STATE_STAYS_ON_TOP,_NET_WM_STATE_STICKY"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except Exception:
        pass

from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import QPoint, QRect, Qt, QThread, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QIcon, QRegion
from PyQt5.QtWidgets import QApplication, QDesktopWidget, QMainWindow, QMenu, QSystemTrayIcon


def resolve_app_icon() -> QIcon:
    """Resolves the Key-caster 'K' keycap icon across source, pipx/venv, and system installs."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "assets", "key-caster.png"),
        os.path.abspath(os.path.join(here, "..", "assets", "key-caster.png")),
        os.path.abspath(os.path.join(here, "..", "assets", "key-caster-512.png")),
        os.path.join(sys.prefix, "share", "icons", "hicolor", "256x256", "apps", "key-caster.png"),
        os.path.expanduser("~/.local/share/icons/hicolor/256x256/apps/key-caster.png"),
        "/usr/share/icons/hicolor/256x256/apps/key-caster.png",
    ]
    for path in candidates:
        if os.path.isfile(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("key-caster")

try:
    from ui.CentralWidget import CentralWidget
    from ui.KeyDisplayer import KeyDisplayer
    from ui.ModKeyDisplayer import ModKeyDisplayer
except ImportError:
    from src.ui.CentralWidget import CentralWidget
    from src.ui.KeyDisplayer import KeyDisplayer
    from src.ui.ModKeyDisplayer import ModKeyDisplayer

try:
    from xkb_resolver import XkbResolver, classify_keyboard_device, get_device_name
except ImportError:
    from src.xkb_resolver import XkbResolver, classify_keyboard_device, get_device_name

try:
    from theme import BUILTIN_THEMES, Theme, resolve_theme
except ImportError:
    from src.theme import BUILTIN_THEMES, Theme, resolve_theme

try:
    from config import (
        DEFAULT_CONFIG,
        VALID_LAYOUTS,
        VALID_POSITIONS,
        VALID_THEMES,
        get_default_config_path,
        load_config,
        save_config,
    )
except ImportError:
    from src.config import (
        DEFAULT_CONFIG,
        VALID_LAYOUTS,
        VALID_POSITIONS,
        VALID_THEMES,
        get_default_config_path,
        load_config,
        save_config,
    )


_caps_led_paths = None


def get_caps_lock_led() -> Optional[bool]:
    """Fast check using sysfs leds."""
    global _caps_led_paths
    import glob
    if _caps_led_paths is None:
        _caps_led_paths = glob.glob("/sys/class/leds/*capslock*/brightness")

    if not _caps_led_paths:
        return None

    for p in _caps_led_paths:
        try:
            with open(p, "r") as f:
                val = f.read().strip()
                if val and val != "0":
                    return True
        except Exception:
            pass
    return False


def get_caps_lock_state() -> bool:
    """Detects active Caps Lock state on Linux via sysfs LED, X11 or xset."""
    led = get_caps_lock_led()
    if led is not None:
        return led

    try:
        import ctypes
        x11 = ctypes.CDLL("libX11.so.6")
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XQueryPointer.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_uint),
        ]
        x11.XQueryPointer.restype = ctypes.c_int
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay.restype = ctypes.c_int

        display = x11.XOpenDisplay(None)
        if display:
            root = x11.XDefaultRootWindow(display)
            root_ret = ctypes.c_ulong()
            child_ret = ctypes.c_ulong()
            rx, ry, wx, wy = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
            mask = ctypes.c_uint()
            x11.XQueryPointer(
                display,
                root,
                ctypes.byref(root_ret),
                ctypes.byref(child_ret),
                ctypes.byref(rx),
                ctypes.byref(ry),
                ctypes.byref(wx),
                ctypes.byref(wy),
                ctypes.byref(mask),
            )
            x11.XCloseDisplay(display)
            if mask.value & 2:
                return True
    except Exception:
        pass

    try:
        out = subprocess.check_output(["xset", "q"], stderr=subprocess.DEVNULL).decode()
        if "Caps Lock:   on" in out:
            return True
    except Exception:
        pass

    return False


SCANCODE_FALLBACK_MAP: Dict[int, str] = {
    1: "esc",
    2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "-", 13: "=", 14: "backspace", 15: "tab",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    26: "[", 27: "]", 28: "enter",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    39: ";", 40: "'", 41: "`", 43: "\\",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
    51: ",", 52: ".", 53: "/", 57: "space", 58: "caps lock",
    102: "↖", 103: "up", 104: "⇞", 105: "left", 106: "right",
    107: "↘", 108: "down", 109: "⇟", 110: "Ins", 111: "delete",
}


def parse_proc_input_devices(description: str, type_name: str = "kbd") -> List[str]:
    """Parses /proc/bus/input/devices safely into deduplicated /dev/input/eventN paths."""
    paths: List[str] = []
    seen = set()
    for block in re.split(r"\r?\n\s*\r?\n", description.strip()):
        if not block:
            continue
        handlers_line = None
        for line in block.splitlines():
            if line.startswith("H: Handlers="):
                handlers_line = line
                break
        if not handlers_line:
            continue
        tokens = handlers_line.split("=", 1)[1].split()
        if type_name not in tokens:
            continue
        ev_match = None
        for tok in tokens:
            ev_match = re.fullmatch(r"event(\d+)", tok)
            if ev_match:
                break
        if not ev_match:
            continue
        dev_path = f"/dev/input/event{ev_match.group(1)}"
        if dev_path not in seen:
            seen.add(dev_path)
            paths.append(dev_path)
    return paths


def patch_keyboard_linux():
    """
    Patches keyboard library internals on Linux:
    1. Bypasses root checks for users in the 'input' group.
    2. Parses /proc/bus/input/devices safely without failing on empty names or missing eventN.
    3. Raises an explicit error if zero input devices can be opened instead of blocking silently.
    4. Gracefully handles stale or disconnected USB devices without exit() or unhandled tracebacks.
    5. Handles dumpkeys console failures cleanly when unprivileged.
    """
    try:
        import queue
        import threading
        import keyboard._nixcommon as nc
        import keyboard._nixkeyboard as nk

        nc.ensure_root = lambda: None
        nk.ensure_root = lambda: None

        orig_event_device = nc.EventDevice

        class RobustEventDevice(orig_event_device):
            def __init__(self, path):
                super().__init__(path)
                self.open_error = None

            @property
            def input_file(self):
                if self._input_file is None:
                    try:
                        self._input_file = open(self.path, "rb")
                        self.open_error = None
                    except (IOError, OSError) as exc:
                        self.open_error = exc
                        return None
                return self._input_file

        class RobustAggregatedEventDevice(object):
            def __init__(self, devices, output=None):
                self.event_queue = queue.Queue()
                self.devices = []
                failed_opens = []
                for d in devices:
                    if d.input_file is not None:
                        self.devices.append(d)
                    else:
                        failed_opens.append((getattr(d, "path", "?"), getattr(d, "open_error", None)))

                if not self.devices:
                    has_perm_err = any(
                        isinstance(err, PermissionError)
                        or getattr(err, "errno", None) in (errno.EACCES, errno.EPERM)
                        for _, err in failed_opens
                    )
                    if has_perm_err:
                        raise PermissionError(
                            "Permission denied opening /dev/input/event* devices. "
                            "Check `id -nG` for 'input'. If missing, run `sudo usermod -aG input $USER` "
                            "and reboot (on Ubuntu/GNOME logout alone may keep the old user session). "
                            "You can also verify with `sudo -E`."
                        )
                    raise RuntimeError(
                        "No readable keyboard input devices found in /dev/input/event*."
                    )

                self.output = output or self.devices[0]

                def start_reading(device):
                    while True:
                        try:
                            event = device.read_event()
                            self.event_queue.put(event)
                        except (OSError, IOError):
                            # USB device disconnected or removed, exit reader thread cleanly
                            break

                for device in self.devices:
                    thread = threading.Thread(target=start_reading, args=[device])
                    thread.daemon = True
                    thread.start()

            def read_event(self):
                return self.event_queue.get(block=True)

            def write_event(self, type, code, value):
                if self.output is not None:
                    self.output.write_event(type, code, value)

        def robust_list_devices_from_proc(type_name):
            try:
                with open("/proc/bus/input/devices", "r", encoding="utf-8", errors="ignore") as f:
                    description = f.read()
            except FileNotFoundError:
                return
            for dev_path in parse_proc_input_devices(description, type_name):
                yield nc.EventDevice(dev_path)

        nc.EventDevice = RobustEventDevice
        nc.AggregatedEventDevice = RobustAggregatedEventDevice
        nc.list_devices_from_proc = robust_list_devices_from_proc

        orig_build_tables = nk.build_tables

        def safe_build_tables():
            try:
                orig_build_tables()
            except Exception:
                mods = {
                    42: "shift",
                    54: "shift",
                    29: "ctrl",
                    97: "ctrl",
                    56: "alt",
                    100: "alt gr",
                    125: "windows",
                    126: "windows",
                    58: "caps lock",
                }
                for sc, name in mods.items():
                    nk.register_key((sc, ()), name)

        nk.build_tables = safe_build_tables
    except Exception:
        pass


patch_keyboard_linux()


def inspect_input_devices() -> Dict[str, object]:
    """Collects user group, keyboard device accessibility, and XkbResolver diagnostics."""
    groups: List[str] = []
    try:
        import grp
        groups = [grp.getgrgid(gid).gr_name for gid in os.getgroups()]
    except Exception:
        pass

    matched_paths: List[str] = []
    proc_error: Optional[str] = None
    try:
        with open("/proc/bus/input/devices", "r", encoding="utf-8", errors="ignore") as f:
            matched_paths = parse_proc_input_devices(f.read(), "kbd")
    except Exception as exc:
        proc_error = str(exc)

    device_entries = []
    for path in matched_paths:
        name = get_device_name(path) or "<unknown>"
        try:
            with open(path, "rb"):
                status = "OK"
                readable = True
        except Exception as exc:
            status = f"ERR: {exc}"
            readable = False
        device_entries.append(
            {"path": path, "name": name, "status": status, "readable": readable}
        )

    resolvers = {}
    for lay in ("auto", "us", "abnt2"):
        r = XkbResolver(layout=lay)
        resolvers[lay] = {
            "available": r.available,
            "rmlvo": getattr(r, "current_rmlvo", None),
            "error": getattr(r, "init_error", None),
        }

    return {
        "groups": groups,
        "proc_error": proc_error,
        "devices": device_entries,
        "resolvers": resolvers,
    }


def run_diagnostics() -> int:
    """Prints environment, input device permissions, and XKB resolver diagnostics."""
    info = inspect_input_devices()
    print("Key-caster Diagnostics")
    print("======================")
    print(
        f"Session: XDG_SESSION_TYPE={os.environ.get('XDG_SESSION_TYPE', '')!r}, "
        f"WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')!r}, "
        f"DISPLAY={os.environ.get('DISPLAY', '')!r}, "
        f"QT_QPA_PLATFORM={os.environ.get('QT_QPA_PLATFORM', '')!r}"
    )
    groups = info["groups"]
    print(f"Groups: {', '.join(groups) if groups else '<unavailable>'}")
    if groups and "input" not in groups and os.geteuid() != 0:
        print("  [!] User is NOT in 'input' group (run `sudo usermod -aG input $USER` and reboot).")

    if info["proc_error"]:
        print(f"Input devices: failed to read /proc/bus/input/devices: {info['proc_error']}")
    else:
        devices = info["devices"]
        print(f"Matched kbd devices: {len(devices)}")
        for d in devices:
            print(f"  {d['path']} ({d['name']}) -> {d['status']}")

    print("XkbResolver:")
    for lay, r in info["resolvers"].items():
        print(f"  {lay}: available={r['available']}, rmlvo={r['rmlvo']}, error={r['error']}")

    has_readable = any(d["readable"] for d in info["devices"])
    return 0 if has_readable else 1


def detect_system_layout() -> str:
    import subprocess
    try:
        out = subprocess.check_output(
            ["setxkbmap", "-query"], universal_newlines=True, stderr=subprocess.DEVNULL
        )
        for line in out.splitlines():
            if line.startswith("layout:"):
                layout = line.split(":", 1)[1].strip()
                if "br" in layout:
                    return "abnt2"
                elif "intl" in layout or "alt-intl" in layout:
                    return "us-intl"
    except Exception:
        pass

    try:
        out = subprocess.check_output(
            ["localectl", "status"], universal_newlines=True, stderr=subprocess.DEVNULL
        )
        for line in out.splitlines():
            if "X11 Layout:" in line:
                layout = line.split(":", 1)[1].strip()
                if "br" in layout:
                    return "abnt2"
                elif "intl" in layout or "alt-intl" in layout:
                    return "us-intl"
    except Exception:
        pass

    return "abnt2"


MODIFIER_SCANCODES = {
    29: "ctrl",      # KEY_LEFTCTRL
    97: "ctrl",      # KEY_RIGHTCTRL
    42: "shift",     # KEY_LEFTSHIFT
    54: "shift",     # KEY_RIGHTSHIFT
    56: "alt",       # KEY_LEFTALT
    100: "alt",      # KEY_RIGHTALT / AltGr
    125: "windows",  # KEY_LEFTMETA
    126: "windows",  # KEY_RIGHTMETA
}


def normalize_mod_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    n = name.lower()
    if "ctrl" in n or "control" in n:
        return "ctrl"
    if "shift" in n:
        return "shift"
    if "alt" in n:
        return "alt"
    if "windows" in n or "super" in n or "meta" in n:
        return "windows"
    return None


class Worker(QThread):
    key_pressed = pyqtSignal(str)
    space_pressed = pyqtSignal()
    modifiers_updated = pyqtSignal(list)
    modifiers_reset = pyqtSignal(tuple)
    layout_switched = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    pause_toggled = pyqtSignal(bool)
    privacy_toggled = pyqtSignal(bool)

    map_keys = {
        "backspace": "⌫",
        "delete": "⌦",
        "enter": "↩",
        "tab": "⇥",
        "esc": "⎋",
        "escape": "⎋",
        "caps lock": "⇪",
        "up": "↑",
        "down": "↓",
        "left": "←",
        "right": "→",
    }

    shift_maps = {
        "abnt2": {
            "~": "^",
            "´": "`",
            "'": '"',
            ";": ":",
            "/": "?",
            ",": "<",
            ".": ">",
            "\\": "|",
            "]": "}",
            "[": "{",
            "=": "+",
            "-": "_",
            "1": "!",
            "2": "@",
            "3": "#",
            "4": "$",
            "5": "%",
            "6": "¨",
            "7": "&",
            "8": "*",
            "9": "(",
            "0": ")",
            "ç": "Ç",
        },
        "us-intl": {
            "~": "^",
            "`": "~",
            "'": '"',
            ";": ":",
            "/": "?",
            ",": "<",
            ".": ">",
            "\\": "|",
            "]": "}",
            "[": "{",
            "=": "+",
            "-": "_",
            "1": "!",
            "2": "@",
            "3": "#",
            "4": "$",
            "5": "%",
            "6": "^",
            "7": "&",
            "8": "*",
            "9": "(",
            "0": ")",
        },
        "us": {
            "`": "~",
            "1": "!",
            "2": "@",
            "3": "#",
            "4": "$",
            "5": "%",
            "6": "^",
            "7": "&",
            "8": "*",
            "9": "(",
            "0": ")",
            "-": "_",
            "=": "+",
            "[": "{",
            "]": "}",
            "\\": "|",
            ";": ":",
            "'": '"',
            ",": "<",
            ".": ">",
            "/": "?",
        },
    }
    shift_maps["br"] = shift_maps["abnt2"]

    def __init__(
        self,
        layout: str = "auto",
        paused: bool = False,
        privacy: bool = False,
        debug: bool = False,
    ):
        super().__init__()
        self._running = True
        self.is_auto = (layout == "auto")
        self.layout = layout
        self.active_auto_layout = detect_system_layout()
        self.is_paused = paused
        self.is_privacy = privacy
        self.debug = debug
        self.is_caps_lock = get_caps_lock_state()

        # Piscina de resolvers em cache para trocar de layout na velocidade da luz
        self.resolvers = {
            "abnt2": XkbResolver(layout="abnt2"),
            "us-intl": XkbResolver(layout="us-intl"),
            "us": XkbResolver(layout="us"),
        }
        if self.active_auto_layout not in self.resolvers:
            self.resolvers[self.active_auto_layout] = XkbResolver(layout=self.active_auto_layout)
        if layout not in self.resolvers and layout != "auto":
            self.resolvers[layout] = XkbResolver(layout=layout)
        self.device_layout_cache = {}
        self.active_modifiers = set()

    def set_paused(self, paused: bool):
        if self.is_paused != paused:
            self.is_paused = paused
            self.pause_toggled.emit(self.is_paused)

    def toggle_pause(self):
        self.set_paused(not self.is_paused)

    def set_privacy(self, privacy: bool):
        if self.is_privacy != privacy:
            self.is_privacy = privacy
            self.privacy_toggled.emit(self.is_privacy)

    def toggle_privacy(self):
        self.set_privacy(not self.is_privacy)

    @property
    def xkb_resolver(self):
        if not self.is_auto:
            return self.resolvers.get(self.layout, self.resolvers["abnt2"])
        return self.resolvers.get(self.active_auto_layout, self.resolvers["abnt2"])

    @xkb_resolver.setter
    def xkb_resolver(self, val):
        self.resolvers[self.layout] = val

    def stop(self):
        self._running = False

    def set_layout(self, layout: str):
        self.is_auto = (layout == "auto")
        self.layout = layout
        if layout not in self.resolvers and layout != "auto":
            self.resolvers[layout] = XkbResolver(layout=layout)
        self.device_layout_cache.clear()
        self.layout_switched.emit(layout)

    def refresh_auto_layout(self):
        # Compatibilidade com timer/modifiers sem resetar resolvers desnecessariamente
        pass

    def get_resolver(self, event) -> XkbResolver:
        """
        Determina dinamicamente o resolver correto para o evento:
        - Se o usuário fixou o layout manualmente (ex: 'us-intl' ou 'abnt2'), respeita o override.
        - Se está em 'auto', detecta o hardware do teclado que gerou o clique (Laptop vs Akko/USB).
        """
        if not self.is_auto:
            return self.resolvers.get(self.layout, self.resolvers["abnt2"])

        dev_path = getattr(event, "device", None)
        if not dev_path:
            return self.resolvers.get(self.active_auto_layout, self.resolvers["abnt2"])

        if dev_path not in self.device_layout_cache:
            detected = classify_keyboard_device(dev_path)
            self.device_layout_cache[dev_path] = (
                detected if detected != "auto" else self.active_auto_layout
            )

        target = self.device_layout_cache[dev_path]
        return self.resolvers.get(target, self.resolvers["abnt2"])

    def run(self):
        patch_keyboard_linux()
        try:
            import keyboard
        except ImportError as exc:
            self.error_occurred.emit(
                f"Failed to import 'keyboard': {exc}\n"
                "Install requirements: pip install -r requirements.txt"
            )
            return

        try:
            if not any(r.available for r in self.resolvers.values()):
                self.error_occurred.emit(
                    "libxkbcommon.so.0 could not be initialized; using basic US scancode fallback."
                )
            last = keyboard.KeyboardEvent(event_type=keyboard.KEY_UP, scan_code=0)
            if hasattr(keyboard, "_os_keyboard") and hasattr(keyboard._os_keyboard, "init"):
                keyboard._os_keyboard.init()
        except Exception as exc:
            self.error_occurred.emit(
                f"Keyboard access error: {exc}\n"
                "To run without sudo, add your user to the input group:\n"
                "  sudo usermod -aG input $USER\n"
                "(then log out and log back in, or reboot if your session keeps old groups)"
            )
            return

        while self._running:
            try:
                e = keyboard.read_event()
            except Exception as exc:
                self.error_occurred.emit(
                    f"Error reading keyboard event: {exc}\n"
                    "Tip: Run with: sudo -E $(which python3) key_caster.py"
                )
                break

            is_key_down = e.event_type == keyboard.KEY_DOWN
            is_holding = (
                is_key_down
                and last.event_type == keyboard.KEY_DOWN
                and last.scan_code == e.scan_code
            )

            # Detect modifier keys directly by scancode or normalized name
            mod_name = MODIFIER_SCANCODES.get(e.scan_code) or normalize_mod_name(e.name)
            if mod_name:
                if is_key_down:
                    self.active_modifiers.add(mod_name)
                else:
                    self.active_modifiers.discard(mod_name)
                self.modifiers_updated.emit(list(self.active_modifiers))
                last = e
                continue

            is_shift = "shift" in self.active_modifiers
            has_super_or_alt = ("windows" in self.active_modifiers or "alt" in self.active_modifiers)

            # Atalho de troca de layout do desktop (Super+Space ou Alt+Shift)
            if is_key_down and not is_holding and self.is_auto:
                if has_super_or_alt and e.scan_code == 57:
                    new_layout = "us-intl" if self.active_auto_layout == "abnt2" else "abnt2"
                    self.active_auto_layout = new_layout
                    self.layout_switched.emit(new_layout)

            # Atalho de Pause / Resume: Super+Shift+P ou Alt+Shift+P (scancode 25)
            if is_key_down and not is_holding and has_super_or_alt and is_shift and (e.scan_code == 25 or e.name == "p"):
                self.is_paused = not self.is_paused
                self.pause_toggled.emit(self.is_paused)
                last = e
                continue

            # Atalho de Privacidade / Mascaramento: Super+Shift+S ou Alt+Shift+S (scancode 31)
            if is_key_down and not is_holding and has_super_or_alt and is_shift and (e.scan_code == 31 or e.name == "s"):
                self.is_privacy = not self.is_privacy
                self.privacy_toggled.emit(self.is_privacy)
                last = e
                continue

            # Se estiver pausado, silencia a captura
            if self.is_paused:
                last = e
                continue

            # Caps Lock toggle
            if is_key_down and not is_holding and (e.scan_code == 58 or e.name in ("caps lock", "capslock")):
                self.is_caps_lock = not self.is_caps_lock
            elif is_key_down:
                led_state = get_caps_lock_led()
                if led_state is not None:
                    self.is_caps_lock = led_state

            resolver = self.get_resolver(e)
            resolved = resolver.resolve(
                e.scan_code, is_shift=is_shift, is_caps_lock=self.is_caps_lock
            )
            if self.debug:
                print(
                    f"[Key-Caster Debug] dev={getattr(e, 'device', None)} "
                    f"sc={e.scan_code} type={e.event_type} name={e.name!r} resolved={resolved}",
                    file=sys.stderr,
                )

            if resolved:
                if resolved["type"] == "modifier":
                    norm_m = normalize_mod_name(resolved.get("name"))
                    if norm_m:
                        if is_key_down:
                            self.active_modifiers.add(norm_m)
                        else:
                            self.active_modifiers.discard(norm_m)
                        self.modifiers_updated.emit(list(self.active_modifiers))
                elif is_key_down and not is_holding:
                    if resolved["type"] == "space":
                        self.space_pressed.emit()
                    else:
                        label = "•" if (self.is_privacy and resolved["type"] == "char") else resolved["name"]
                        self.key_pressed.emit(label)
                    self.modifiers_updated.emit(list(self.active_modifiers))
            else:
                if is_key_down and not is_holding:
                    raw_name = e.name
                    if not raw_name or raw_name == "unknown":
                        raw_name = SCANCODE_FALLBACK_MAP.get(e.scan_code)

                    if raw_name and raw_name != "unknown":
                        eff_caps = self.is_caps_lock ^ is_shift
                        if is_shift:
                            active_table = self.shift_maps.get(
                                self.layout, self.shift_maps.get("abnt2", {})
                            )
                            if raw_name in active_table:
                                raw_name = active_table[raw_name]
                        if len(raw_name) == 1 and raw_name.isalpha():
                            raw_name = raw_name.upper() if eff_caps else raw_name.lower()

                        if raw_name == "space":
                            self.space_pressed.emit()
                        else:
                            key_label = self.map_keys.get(raw_name, raw_name)
                            if self.is_privacy and key_label not in self.map_keys.values():
                                key_label = "•"
                            self.key_pressed.emit(key_label)
                    self.modifiers_updated.emit(list(self.active_modifiers))

            last = e


class MainWindow(QMainWindow):
    def __init__(
        self,
        timeout: float = 2.0,
        max_keys: int = 5,
        font_size: int = 32,
        opacity: float = 0.92,
        bg_alpha: Optional[float] = 1.0,
        theme: str = "dark",
        custom_theme: Optional[dict] = None,
        layout: str = "auto",
        start_worker: bool = True,
        paused: bool = False,
        privacy: bool = False,
        config_path: str = None,
        save_state_enabled: bool = False,
        enable_tray: Optional[bool] = None,
        debug: bool = False,
    ):
        super().__init__()

        self.timeout = timeout
        self.max_keys = max_keys
        self.font_size = font_size
        self.opacity_val = max(0.1, min(1.0, float(opacity)))
        if bg_alpha is None or bg_alpha == 1.0:
            self.bg_alpha = self.opacity_val if self.opacity_val < 1.0 else 1.0
        else:
            self.bg_alpha = float(bg_alpha)
        self.theme_name = theme or "dark"
        self.custom_theme = custom_theme
        self.theme = resolve_theme(self.theme_name, custom_dict=self.custom_theme, bg_alpha=self.bg_alpha)
        self.layout = layout
        self.is_paused = paused
        self.is_privacy = privacy
        self.config_path = config_path
        self.save_state_enabled = save_state_enabled
        self._drag_pos = QPoint()
        self._setting_preset = False
        self._adjusting_width = False

        self.app_icon = resolve_app_icon()
        self.setWindowTitle("Key-caster")
        self.setObjectName("key-caster")
        if not self.app_icon.isNull():
            self.setWindowIcon(self.app_icon)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_X11DoNotAcceptFocus, True)
        self.setAttribute(Qt.WA_X11NetWmWindowTypeDock, True)
        self._apply_window_opacity()

        # Ensure window stays on top and bypasses window managers so it cannot be tiled
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint
            | Qt.FramelessWindowHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.X11BypassWindowManagerHint
            | Qt.BypassWindowManagerHint
            | Qt.Tool,
        )

        self.setStyleSheet("QMainWindow { background: transparent; border: none; }")

        self.key_dis = KeyDisplayer(self, max_keys=max_keys, font_size=font_size, theme=self.theme)
        self.mod_dis = ModKeyDisplayer(self, theme=self.theme)
        self.central_widget = CentralWidget(
            self, self.key_dis, self.mod_dis, theme=self.theme, bg_alpha=self.bg_alpha
        )
        self.setCentralWidget(self.central_widget)

        self.current_position = "bottom-right"
        self.is_custom_pos = False

        self.setFixedSize(220, 100)

        # Inactivity auto-clear / auto-hide timer
        self.inactivity_timer = QTimer(self)
        self.inactivity_timer.setSingleShot(True)
        self.inactivity_timer.timeout.connect(self.on_inactivity_timeout)

        # Periodic check for layout changes in active desktop session
        self.layout_timer = QTimer(self)
        self.layout_timer.setInterval(1500)
        self.layout_timer.timeout.connect(self.on_check_layout_change)
        self.layout_timer.start()

        # Background worker for keyboard events
        self.worker = Worker(layout=layout, paused=paused, privacy=privacy, debug=debug)
        self.worker.key_pressed.connect(self.on_key_pressed)
        self.worker.space_pressed.connect(self.on_space_pressed)
        self.worker.modifiers_updated.connect(self.on_modifiers_updated)
        self.worker.modifiers_reset.connect(self.on_modifiers_reset)
        self.worker.layout_switched.connect(self.on_layout_switched)
        self.worker.error_occurred.connect(self.on_worker_error)
        self.worker.pause_toggled.connect(self.on_pause_toggled)
        self.worker.privacy_toggled.connect(self.on_privacy_toggled)

        if self.is_paused:
            self.key_dis.set_paused(True)

        self.tray_icon: Optional[QSystemTrayIcon] = None
        self.tray_menu: Optional[QMenu] = None
        should_enable_tray = start_worker if enable_tray is None else enable_tray
        if should_enable_tray:
            self.setup_tray_icon()

        if start_worker:
            self.worker.start()

    def setup_tray_icon(self):
        """Creates the top-bar / system tray indicator using the black 'K' keycap icon."""
        try:
            self.tray_icon = QSystemTrayIcon(self.app_icon, self)
            self.tray_menu = QMenu()
            self._apply_menu_style(self.tray_menu)
            self.tray_menu.aboutToShow.connect(lambda: self._populate_context_menu(self.tray_menu, from_tray=True))
            self._populate_context_menu(self.tray_menu, from_tray=True)
            self.tray_icon.setContextMenu(self.tray_menu)
            self.tray_icon.activated.connect(self.on_tray_activated)
            self.update_tray_tooltip()
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon.show()
        except Exception:
            self.tray_icon = None

    def update_tray_tooltip(self):
        if not self.tray_icon:
            return
        if self.is_paused:
            status = "Key-caster — Paused"
        elif self.is_privacy:
            status = "Key-caster — Active (Privacy Masking)"
        else:
            status = "Key-caster — Active"
        self.tray_icon.setToolTip(status)

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if not self.isVisible():
                self.show()
            self.raise_()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.toggle_pause()

    @pyqtSlot(str)
    def on_layout_switched(self, layout: str):
        if hasattr(self, "worker") and not self.worker.is_auto:
            self.layout = layout

    def _apply_window_opacity(self):
        qpa = QApplication.platformName() if QApplication.instance() else ""
        if qpa != "wayland":
            self.setWindowOpacity(self.opacity_val)

    def set_opacity(self, opacity: float):
        self.opacity_val = max(0.1, min(1.0, float(opacity)))
        self._apply_window_opacity()
        self.bg_alpha = self.opacity_val
        if hasattr(self, "central_widget") and hasattr(self, "theme"):
            self.central_widget.apply_theme(self.theme, bg_alpha=self.bg_alpha)
        self.save_state()

    def set_theme(self, theme_name: str):
        self.theme_name = theme_name
        self.theme = resolve_theme(self.theme_name, custom_dict=self.custom_theme, bg_alpha=self.bg_alpha)
        if hasattr(self, "central_widget"):
            self.central_widget.apply_theme(self.theme, bg_alpha=self.bg_alpha)
        if hasattr(self, "key_dis"):
            self.key_dis.apply_theme(self.theme)
        if hasattr(self, "mod_dis"):
            self.mod_dis.apply_theme(self.theme)
        self.save_state()

    def set_bg_alpha(self, alpha: float):
        self.bg_alpha = max(0.05, min(1.0, float(alpha)))
        if hasattr(self, "central_widget") and hasattr(self, "theme"):
            self.central_widget.apply_theme(self.theme, bg_alpha=self.bg_alpha)
        self.save_state()

    def save_state(self):
        if not self.save_state_enabled:
            return

        current_layout = "auto" if (hasattr(self, "worker") and self.worker.is_auto) else self.layout
        pos = "custom" if self.is_custom_pos else self.current_position
        data = {
            "position": pos,
            "custom_x": self.x() if self.is_custom_pos else None,
            "custom_y": self.y() if self.is_custom_pos else None,
            "layout": current_layout,
            "timeout": self.timeout,
            "opacity": self.opacity_val,
            "bg_alpha": self.bg_alpha,
            "theme": self.theme_name,
            "custom_theme": self.custom_theme,
            "font_size": self.font_size,
            "max_keys": self.max_keys,
            "privacy": self.is_privacy,
            "paused": self.is_paused,
        }
        save_config(data, self.config_path)

    def restore_position(
        self,
        position: str = "bottom-right",
        custom_x: Optional[int] = None,
        custom_y: Optional[int] = None,
    ):
        self._setting_preset = True
        try:
            if position == "custom" and custom_x is not None and custom_y is not None:
                # Check if coordinates intersect with or are contained by any connected screen
                valid = False
                screens = QApplication.screens()
                for screen in screens:
                    geo = screen.geometry()
                    target_rect = QtCore.QRect(custom_x, custom_y, self.width(), self.height())
                    if geo.intersects(target_rect) or geo.contains(QPoint(custom_x, custom_y)):
                        valid = True
                        break

                if valid:
                    self.is_custom_pos = True
                    self.current_position = "custom"
                    self.move(custom_x, custom_y)
                    self.clamp_to_screen()
                    return

            preset = position if position in VALID_POSITIONS and position != "custom" else "bottom-right"
            self.location_on_the_screen(preset)
        finally:
            self._setting_preset = False

    def location_on_the_screen(self, position: str = "bottom-right", margin_x: int = 40, margin_y: int = 60):
        self._setting_preset = True
        try:
            self.current_position = position.lower()
            self.is_custom_pos = False

            screen = QApplication.primaryScreen()
            if screen:
                ag = screen.availableGeometry()
            else:
                ag = QDesktopWidget().availableGeometry()

            pos = self.current_position
            if pos == "bottom-left":
                x = ag.x() + margin_x
                y = ag.y() + ag.height() - self.height() - margin_y
            elif pos == "bottom-center":
                x = ag.x() + (ag.width() - self.width()) // 2
                y = ag.y() + ag.height() - self.height() - margin_y
            elif pos == "top-right":
                x = ag.x() + ag.width() - self.width() - margin_x
                y = ag.y() + margin_y
            elif pos == "top-left":
                x = ag.x() + margin_x
                y = ag.y() + margin_y
            elif pos == "top-center":
                x = ag.x() + (ag.width() - self.width()) // 2
                y = ag.y() + margin_y
            elif pos == "center":
                x = ag.x() + (ag.width() - self.width()) // 2
                y = ag.y() + (ag.height() - self.height()) // 2
            else:  # bottom-right
                x = ag.x() + ag.width() - self.width() - margin_x
                y = ag.y() + ag.height() - self.height() - margin_y

            self.move(x, y)
            self.save_state()
        finally:
            self._setting_preset = False

    def update_card_width(self):
        # Card size is strictly fixed at 220x100 to prevent resizing/jumping
        pass

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        qpa = QApplication.platformName() if QApplication.instance() else ""
        if qpa == "xcb":
            try:
                make_window_sticky_and_top(int(self.winId()))
            except Exception:
                pass

    @pyqtSlot(str)
    def on_key_pressed(self, key_label: str):
        if self.is_paused:
            return
        self.key_dis.add_key(key_label)
        self.update_card_width()
        if not self.isVisible():
            self.show()
        self.raise_()
        if self.timeout > 0:
            self.inactivity_timer.start(int(self.timeout * 1000))

    @pyqtSlot(list)
    def on_modifiers_updated(self, modifiers: list):
        if self.is_paused:
            return
        self.mod_dis.set_modifiers(modifiers)
        if not self.isVisible():
            self.show()
        self.raise_()
        if self.timeout > 0:
            self.inactivity_timer.start(int(self.timeout * 1000))

    @pyqtSlot(tuple)
    def on_modifiers_reset(self, modifiers: tuple):
        if self.is_paused:
            return
        self.mod_dis.reset_modifiers(modifiers)

    @pyqtSlot()
    def on_space_pressed(self):
        if self.is_paused:
            return
        self.clear_display()

    @pyqtSlot(bool)
    def on_pause_toggled(self, is_paused: bool):
        self.is_paused = is_paused
        self.clear_display()
        self.key_dis.set_paused(is_paused)
        self.update_card_width()
        self.update_tray_tooltip()

    @pyqtSlot(bool)
    def on_privacy_toggled(self, is_privacy: bool):
        self.is_privacy = is_privacy
        self.update_tray_tooltip()

    def toggle_pause(self):
        if hasattr(self, "worker") and self.worker:
            self.worker.toggle_pause()
        else:
            self.on_pause_toggled(not self.is_paused)

    def toggle_privacy(self):
        if hasattr(self, "worker") and self.worker:
            self.worker.toggle_privacy()
        else:
            self.on_privacy_toggled(not self.is_privacy)

    @pyqtSlot()
    def on_inactivity_timeout(self):
        self.key_dis.clear_keys()
        self.mod_dis.reset_all()
        if hasattr(self, "worker") and self.worker and hasattr(self.worker, "active_modifiers"):
            self.worker.active_modifiers.clear()
        self.update_card_width()

    @pyqtSlot(str)
    def on_worker_error(self, message: str):
        print(f"\n[Key-Caster Warning] {message}\n", file=sys.stderr)
        if getattr(self, "tray_icon", None) is not None:
            self.tray_icon.setToolTip("Key-caster — Input Error (see terminal)")

    def clear_display(self):
        self.key_dis.clear_keys()
        self.mod_dis.reset_all()
        if hasattr(self, "worker") and self.worker and hasattr(self.worker, "active_modifiers"):
            self.worker.active_modifiers.clear()
        self.update_card_width()

    def toggle_auto_hide(self):
        if self.timeout > 0:
            self.timeout = 0
            self.inactivity_timer.stop()
        else:
            self.timeout = 2.0
        self.save_state()

    def set_keyboard_layout(self, layout: str):
        self.layout = layout
        if hasattr(self, "worker") and self.worker:
            self.worker.set_layout(layout)
        self.save_state()

    @pyqtSlot()
    def on_check_layout_change(self):
        if hasattr(self, "worker") and self.worker:
            self.worker.refresh_auto_layout()

    def get_desktop_screens(self):
        """Returns list of connected screens."""
        if hasattr(QApplication, "screens"):
            screens = QApplication.screens()
            if screens:
                return screens
        return []

    def get_desktop_region(self):
        """Returns the union QRegion of all available screen geometries."""
        region = QRegion()
        for s in self.get_desktop_screens():
            region = region.united(QRegion(s.availableGeometry()))
        if region.isEmpty():
            desktop = QApplication.desktop()
            if desktop:
                region = QRegion(desktop.availableGeometry())
        return region

    def clamp_coordinates(self, target_x: int, target_y: int, cursor_pos: Optional[QPoint] = None) -> Tuple[int, int]:
        """Clamps (target_x, target_y) so the window stays completely within visible screen boundaries."""
        w = self.width()
        h = self.height()
        region = self.get_desktop_region()
        if region.isEmpty():
            return target_x, target_y

        target_rect = QRect(target_x, target_y, w, h)
        if QRegion(target_rect).subtracted(region).isEmpty():
            return target_x, target_y

        screens = self.get_desktop_screens()
        chosen_screen = None
        if cursor_pos:
            for s in screens:
                if s.availableGeometry().contains(cursor_pos):
                    chosen_screen = s
                    break
        if not chosen_screen:
            center = cursor_pos if cursor_pos else QPoint(target_x + w // 2, target_y + h // 2)
            if screens:
                chosen_screen = min(
                    screens,
                    key=lambda s: (s.availableGeometry().center().x() - center.x()) ** 2
                    + (s.availableGeometry().center().y() - center.y()) ** 2,
                )
            else:
                chosen_screen = QApplication.primaryScreen()

        if chosen_screen:
            ag = chosen_screen.availableGeometry()
        else:
            desktop = QApplication.desktop()
            ag = desktop.availableGeometry() if desktop else QRect(0, 0, 1920, 1080)

        max_x = max(ag.left(), ag.right() - w + 1)
        min_x = ag.left()
        cx = max(min_x, min(target_x, max_x))

        max_y = max(ag.top(), ag.bottom() - h + 1)
        min_y = ag.top()
        cy = max(min_y, min(target_y, max_y))

        # Check if clamping only one axis keeps the window inside the multi-monitor desktop
        if QRegion(QRect(target_x, cy, w, h)).subtracted(region).isEmpty():
            return target_x, cy
        if QRegion(QRect(cx, target_y, w, h)).subtracted(region).isEmpty():
            return cx, target_y

        return cx, cy

    def clamp_to_screen(self):
        """Ensures the current window position is fully within visible screen bounds."""
        cx, cy = self.clamp_coordinates(self.x(), self.y())
        if cx != self.x() or cy != self.y():
            self.move(cx, cy)

    # Mouse drag-and-drop to position the overlay anywhere
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            qpa = QApplication.platformName() if QApplication.instance() else ""
            if qpa == "wayland":
                handle = self.windowHandle()
                if handle and hasattr(handle, "startSystemMove") and handle.startSystemMove():
                    event.accept()
                    return

            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton and hasattr(self, "_drag_pos"):
            self.is_custom_pos = True
            self.current_position = "custom"
            target_pos = event.globalPos() - self._drag_pos
            clamped_x, clamped_y = self.clamp_coordinates(
                target_pos.x(), target_pos.y(), cursor_pos=event.globalPos()
            )
            self.move(clamped_x, clamped_y)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.is_custom_pos:
            self.clamp_to_screen()
            self.save_state()
            event.accept()

    def moveEvent(self, event):
        super().moveEvent(event)
        if not getattr(self, "_setting_preset", False) and not getattr(self, "_adjusting_width", False):
            self.is_custom_pos = True
            self.current_position = "custom"

    def _apply_menu_style(self, menu: QMenu):
        menu.setStyleSheet("""
            QMenu {
                background-color: #27272a;
                color: #fafafa;
                border: 1px solid #3f3f46;
                padding: 4px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #3b82f6;
            }
        """)

    def _populate_context_menu(self, menu: QMenu, from_tray: bool = False):
        menu.clear()

        if from_tray:
            show_act = menu.addAction("Show / Raise Overlay")
            show_act.triggered.connect(lambda: (self.show(), self.raise_()))
            menu.addSeparator()

        clear_act = menu.addAction("Clear Keys")
        clear_act.triggered.connect(self.clear_display)

        auto_hide_text = "Disable Auto-Hide" if self.timeout > 0 else "Enable Auto-Hide"
        toggle_act = menu.addAction(auto_hide_text)
        toggle_act.triggered.connect(self.toggle_auto_hide)

        pause_text = "Resume Capturing (Super+Shift+P)" if self.is_paused else "Pause Capturing (Super+Shift+P)"
        pause_act = menu.addAction(pause_text)
        pause_act.triggered.connect(self.toggle_pause)

        privacy_text = "Disable Privacy Masking (Super+Shift+S)" if self.is_privacy else "Enable Privacy Masking (Super+Shift+S)"
        privacy_act = menu.addAction(privacy_text)
        privacy_act.triggered.connect(self.toggle_privacy)

        layout_menu = menu.addMenu("Keyboard Layout")
        self._apply_menu_style(layout_menu)
        l_group = QtWidgets.QActionGroup(menu)
        l_auto = layout_menu.addAction("Auto (Per-Device: Notebook=BR, External=US)")
        l_us_intl = layout_menu.addAction("US International (alt-intl)")
        l_abnt2 = layout_menu.addAction("BR ABNT2 (ThinkPad)")
        l_us = layout_menu.addAction("US Standard")

        for act, val in ((l_auto, "auto"), (l_us_intl, "us-intl"), (l_abnt2, "abnt2"), (l_us, "us")):
            act.setCheckable(True)
            l_group.addAction(act)
            act.triggered.connect(lambda _checked=False, v=val: self.set_keyboard_layout(v))

        current = "auto" if (hasattr(self, "worker") and self.worker.is_auto) else self.layout
        if current == "auto":
            l_auto.setChecked(True)
        elif current in ("us-intl", "intl", "alt-intl"):
            l_us_intl.setChecked(True)
        elif current in ("abnt2", "br"):
            l_abnt2.setChecked(True)
        elif current == "us":
            l_us.setChecked(True)

        theme_menu = menu.addMenu("Theme")
        self._apply_menu_style(theme_menu)
        t_group = QtWidgets.QActionGroup(menu)
        for key, t_obj in BUILTIN_THEMES.items():
            act = theme_menu.addAction(t_obj.label)
            act.setCheckable(True)
            t_group.addAction(act)
            if self.theme_name == key:
                act.setChecked(True)
            act.triggered.connect(lambda _checked=False, k=key: self.set_theme(k))

        if self.custom_theme:
            act_custom = theme_menu.addAction("Custom")
            act_custom.setCheckable(True)
            t_group.addAction(act_custom)
            if self.theme_name == "custom":
                act_custom.setChecked(True)
            act_custom.triggered.connect(lambda _checked=False: self.set_theme("custom"))

        pos_menu = menu.addMenu("Position")
        self._apply_menu_style(pos_menu)
        for label, preset in (
            ("Bottom Right", "bottom-right"),
            ("Bottom Center", "bottom-center"),
            ("Bottom Left", "bottom-left"),
            ("Top Right", "top-right"),
            ("Top Center", "top-center"),
            ("Top Left", "top-left"),
            ("Center", "center"),
        ):
            p_act = pos_menu.addAction(label)
            p_act.triggered.connect(lambda _checked=False, p=preset: self.location_on_the_screen(p))

        opacity_menu = menu.addMenu("Opacity")
        self._apply_menu_style(opacity_menu)
        o_group = QtWidgets.QActionGroup(menu)
        op_actions = []
        for label, val in (("100%", 1.0), ("90%", 0.90), ("80%", 0.80), ("70%", 0.70), ("50%", 0.50)):
            o_act = opacity_menu.addAction(label)
            o_act.setCheckable(True)
            o_group.addAction(o_act)
            o_act.triggered.connect(lambda _checked=False, v=val: self.set_opacity(v))
            op_actions.append((o_act, val))

        closest_act = min(op_actions, key=lambda pair: abs(pair[1] - self.opacity_val))[0]
        closest_act.setChecked(True)

        menu.addSeparator()
        exit_act = menu.addAction("Exit Key-caster")
        exit_act.triggered.connect(self._exit_application)

    def _exit_application(self):
        self.close()
        app = QApplication.instance()
        if app:
            app.quit()

    # Context menu for quick actions
    def contextMenuEvent(self, event):
        menu = QMenu(self)
        self._apply_menu_style(menu)
        self._populate_context_menu(menu, from_tray=False)
        menu.exec_(self.mapToGlobal(event.pos()))

    def closeEvent(self, event):
        self.save_state()
        if getattr(self, "tray_icon", None) is not None:
            self.tray_icon.hide()
        if hasattr(self, "worker") and self.worker:
            self.worker.stop()
            if self.worker.isRunning():
                self.worker.terminate()
                self.worker.wait(100)
        event.accept()
        app = QApplication.instance()
        if app:
            app.quit()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Key-caster: Lightweight on-screen keystroke displayer for Linux."
    )
    parser.add_argument(
        "-P",
        "--platform",
        type=str,
        default="auto",
        choices=["auto", "xcb", "wayland"],
        help="Qt platform plugin backend (default: auto)",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=str,
        default=None,
        help="Path to configuration file (default: ~/.config/key-caster/config.toml)",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        default=False,
        help="Disable loading and saving user configuration file",
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=float,
        default=None,
        help="Inactivity timeout in seconds before clearing keystrokes (default: 2.0, 0 to disable)",
    )
    parser.add_argument(
        "-m",
        "--max-keys",
        type=int,
        default=None,
        help="Maximum number of simultaneous keys displayed (default: 5)",
    )
    parser.add_argument(
        "-s",
        "--font-size",
        type=int,
        default=None,
        help="Font size for keys in pixels (default: 32)",
    )
    parser.add_argument(
        "-o",
        "--opacity",
        type=float,
        default=None,
        help="Overlay opacity between 0.1 and 1.0 (default: 0.92)",
    )
    parser.add_argument(
        "-p",
        "--position",
        type=str,
        default=None,
        choices=[
            "bottom-right",
            "bottom-left",
            "bottom-center",
            "top-right",
            "top-left",
            "top-center",
            "center",
        ],
        help="Screen position preset (default: bottom-right)",
    )
    parser.add_argument(
        "-l",
        "--layout",
        type=str,
        default=None,
        choices=["auto", "abnt2", "br", "us-intl", "us"],
        help="Keyboard layout for shift mappings (default: auto)",
    )
    parser.add_argument(
        "--paused",
        action="store_true",
        default=None,
        help="Start application with key capturing paused",
    )
    parser.add_argument(
        "--privacy",
        action="store_true",
        default=None,
        help="Start application with privacy masking enabled (display bullets)",
    )
    parser.add_argument(
        "--theme",
        type=str,
        default=None,
        choices=sorted(list(VALID_THEMES)),
        help="Theme preset name (e.g. dark, catppuccin-mocha, tokyo-night, nord, dracula, gruvbox-dark, light)",
    )
    parser.add_argument(
        "--bg-alpha",
        type=float,
        default=None,
        help="Background card alpha transparency between 0.05 and 1.0 (default: 1.0)",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        default=False,
        help="Print input device permissions and XKB resolver diagnostics, then exit",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=False,
        help="Log captured evdev events and key resolution details to stderr",
    )
    return parser


def main():
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.diagnose:
        sys.exit(run_diagnostics())

    # Route Qt platform plugin dynamically (override system defaults like 'wayland;xcb' that break overlays)
    if args.platform == "xcb":
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    elif args.platform == "wayland":
        os.environ["QT_QPA_PLATFORM"] = "wayland"
    else:  # auto
        if os.environ.get("DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "xcb"
        elif os.environ.get("WAYLAND_DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "wayland"

    if args.no_config:
        cfg = dict(DEFAULT_CONFIG)
        save_state_enabled = False
    else:
        cfg = load_config(args.config)
        save_state_enabled = True

    timeout = args.timeout if args.timeout is not None else cfg.get("timeout", 2.0)
    max_keys = args.max_keys if args.max_keys is not None else cfg.get("max_keys", 5)
    font_size = args.font_size if args.font_size is not None else cfg.get("font_size", 32)
    opacity = args.opacity if args.opacity is not None else cfg.get("opacity", 0.92)
    bg_alpha = args.bg_alpha if args.bg_alpha is not None else cfg.get("bg_alpha", 1.0)
    theme = args.theme if args.theme is not None else cfg.get("theme", "dark")
    custom_theme = cfg.get("custom_theme", None)
    layout = args.layout if args.layout is not None else cfg.get("layout", "auto")
    paused = args.paused if args.paused is not None else cfg.get("paused", False)
    privacy = args.privacy if args.privacy is not None else cfg.get("privacy", False)

    position = args.position if args.position is not None else cfg.get("position", "bottom-right")
    custom_x = None if args.position is not None else cfg.get("custom_x")
    custom_y = None if args.position is not None else cfg.get("custom_y")

    app = QApplication(sys.argv)
    app.setApplicationName("key-caster")
    app.setOrganizationName("key-caster")
    app.setDesktopFileName("key-caster")
    app_icon = resolve_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    # Enable clean termination handling in Qt event loop
    signal.signal(signal.SIGINT, lambda *_: (app.quit(), os._exit(0)))
    signal.signal(signal.SIGTERM, lambda *_: (app.quit(), os._exit(0)))
    sigint_timer = QTimer()
    sigint_timer.start(250)
    sigint_timer.timeout.connect(lambda: None)

    window = MainWindow(
        timeout=timeout,
        max_keys=max_keys,
        font_size=font_size,
        opacity=opacity,
        bg_alpha=bg_alpha,
        theme=theme,
        custom_theme=custom_theme,
        layout=layout,
        paused=paused,
        privacy=privacy,
        config_path=args.config,
        save_state_enabled=save_state_enabled,
        debug=args.debug,
    )
    window.restore_position(position=position, custom_x=custom_x, custom_y=custom_y)
    window.show()

    ret = app.exec_()
    # Explicitly exit process to terminate blocked evdev reader threads cleanly
    os._exit(ret)


if __name__ == "__main__":
    main()

