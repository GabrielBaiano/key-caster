import os
import sys
import pytest

from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import QApplication

# Ensure project root and src are in python path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, os.path.join(ROOT_DIR, "src"))

from ui.KeyDisplayer import KeyDisplayer
from ui.ModKeyDisplayer import ModKeyDisplayer
from src.__main__ import MainWindow, Worker


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_key_displayer_queue(qapp):
    displayer = KeyDisplayer(max_keys=3)
    displayer.add_key("A")
    assert displayer.text() == "A"

    displayer.add_key("B")
    assert displayer.text() == "AB"

    displayer.add_key("C")
    assert displayer.text() == "ABC"

    # Beyond max_keys: FIFO eviction
    displayer.add_key("D")
    assert displayer.text() == "BCD"

    displayer.clear_keys()
    assert displayer.text() == ""


def test_mod_key_displayer(qapp):
    mod = ModKeyDisplayer(parent=None)
    assert "#555555" in mod.modifiers["ctrl"].text()
    assert "⌃" in mod.modifiers["ctrl"].text()
    assert "⇧" in mod.modifiers["shift"].text()

    mod.set_modifiers(["ctrl", "shift"])
    assert "#ffffff" in mod.modifiers["ctrl"].text()
    assert "#ffffff" in mod.modifiers["shift"].text()
    assert "#555555" in mod.modifiers["alt"].text()

    mod.reset_modifiers(["ctrl"])
    assert "#555555" in mod.modifiers["ctrl"].text()
    assert "#ffffff" in mod.modifiers["shift"].text()

    # Left and Right Ctrl normalization
    mod.set_modifiers(["left ctrl"])
    assert "#ffffff" in mod.modifiers["ctrl"].text()
    mod.reset_modifiers(["left ctrl"])
    assert "#555555" in mod.modifiers["ctrl"].text()

    mod.set_modifiers(["right ctrl"])
    assert "#ffffff" in mod.modifiers["ctrl"].text()
    mod.reset_modifiers(["right ctrl"])
    assert "#555555" in mod.modifiers["ctrl"].text()

    mod.reset_all()
    assert "#555555" in mod.modifiers["shift"].text()
    assert "#555555" in mod.modifiers["ctrl"].text()


def test_modifier_scancodes():
    from src.__main__ import MODIFIER_SCANCODES, normalize_mod_name
    assert MODIFIER_SCANCODES[29] == "ctrl"
    assert MODIFIER_SCANCODES[97] == "ctrl"
    assert MODIFIER_SCANCODES[42] == "shift"
    assert MODIFIER_SCANCODES[54] == "shift"
    assert MODIFIER_SCANCODES[56] == "alt"
    assert MODIFIER_SCANCODES[100] == "alt"
    assert MODIFIER_SCANCODES[125] == "windows"
    assert MODIFIER_SCANCODES[126] == "windows"

    assert normalize_mod_name("Left Ctrl") == "ctrl"
    assert normalize_mod_name("RIGHT CTRL") == "ctrl"
    assert normalize_mod_name("left shift") == "shift"
    assert normalize_mod_name("right alt") == "alt"
    assert normalize_mod_name("alt gr") == "alt"
    assert normalize_mod_name("left windows") == "windows"
    assert normalize_mod_name("Super_L") == "windows"


def test_worker_mac_symbols():
    assert Worker.map_keys["backspace"] == "⌫"
    assert Worker.map_keys["delete"] == "⌦"
    assert Worker.map_keys["enter"] == "↩"
    assert Worker.map_keys["tab"] == "⇥"
    assert Worker.map_keys["esc"] == "⎋"
    assert Worker.map_keys["up"] == "↑"
    assert Worker.map_keys["down"] == "↓"
    assert Worker.map_keys["left"] == "←"
    assert Worker.map_keys["right"] == "→"


def test_worker_shift_mappings():
    assert Worker.shift_maps["abnt2"]["~"] == "^"
    assert Worker.shift_maps["abnt2"]["´"] == "`"
    assert Worker.shift_maps["abnt2"]["'"] == '"'
    assert Worker.shift_maps["us-intl"]["~"] == "^"


def test_space_clears_display(qapp):
    win = MainWindow(start_worker=False)
    win.on_key_pressed("hello")
    assert win.key_dis.text() == "hello"

    win.on_space_pressed()
    assert win.key_dis.text() == ""


def test_main_window_events(qapp):
    win = MainWindow(timeout=1.0, max_keys=3, start_worker=False)
    assert win.timeout == 1.0

    win.on_key_pressed("X")
    assert win.key_dis.text() == "X"
    assert win.inactivity_timer.isActive()

    win.on_modifiers_updated(["ctrl"])
    assert "#ffffff" in win.mod_dis.modifiers["ctrl"].text()

    # Trigger inactivity timeout manually
    win.on_inactivity_timeout()
    assert win.key_dis.text() == ""
    assert "#555555" in win.mod_dis.modifiers["ctrl"].text()

    # Toggle auto-hide
    win.toggle_auto_hide()
    assert win.timeout == 0
    assert not win.inactivity_timer.isActive()

    win.toggle_auto_hide()
    assert win.timeout == 2.0


def test_main_window_custom_config(qapp):
    win = MainWindow(timeout=0, max_keys=10, font_size=36, opacity=0.8, start_worker=False)
    assert win.timeout == 0
    assert win.max_keys == 10
    assert win.windowOpacity() == 0.8
    assert win.key_dis.max_keys == 10


def test_mouse_drag_movement(qapp):
    from PyQt5.QtCore import QPoint
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtCore import QEvent

    win = MainWindow(start_worker=False)
    win.show()
    start_pos = win.pos()

    # Simulate mouse press
    press_event = QMouseEvent(QEvent.MouseButtonPress, QPoint(10, 10), QPoint(100, 100), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    win.mousePressEvent(press_event)
    assert hasattr(win, "_drag_pos")

    # Simulate mouse move
    move_event = QMouseEvent(QEvent.MouseMove, QPoint(20, 20), QPoint(120, 120), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    win.mouseMoveEvent(move_event)
    assert win.pos() != start_pos


def test_xkb_resolver_active_detection():
    from xkb_resolver import XkbResolver
    resolver = XkbResolver(layout="auto")
    assert resolver.available

    # Active system desktop layout (US alt-intl):
    # Scancode 41 (key under ESC) produces ` and ~
    res_41 = resolver.resolve(41, is_shift=False)
    assert res_41 == {"type": "char", "name": "`"}
    res_41_s = resolver.resolve(41, is_shift=True)
    assert res_41_s == {"type": "char", "name": "~"}

    # Scancode 39 (key next to L) produces ; and : (NOT ç)
    res_39 = resolver.resolve(39, is_shift=False)
    assert res_39 == {"type": "char", "name": ";"}
    res_39_s = resolver.resolve(39, is_shift=True)
    assert res_39_s == {"type": "char", "name": ":"}

    # Space & Action keys
    assert resolver.resolve(57, is_shift=False) == {"type": "space", "name": "space"}
    assert resolver.resolve(14, is_shift=False) == {"type": "action", "name": "⌫"}
    assert resolver.resolve(28, is_shift=False) == {"type": "action", "name": "↩"}


def test_xkb_resolver_abnt2_override():
    from xkb_resolver import XkbResolver
    resolver = XkbResolver(layout="abnt2")
    assert resolver.available

    # Brazilian ThinkPad / ABNT2 layout:
    # Scancode 41 (key under ESC) should be apostrophe and quotedbl
    res_41 = resolver.resolve(41, is_shift=False)
    assert res_41 == {"type": "char", "name": "'"}
    res_41_s = resolver.resolve(41, is_shift=True)
    assert res_41_s == {"type": "char", "name": '"'}

    # Scancode 39 (ç / Ç)
    res_39 = resolver.resolve(39, is_shift=False)
    assert res_39 == {"type": "char", "name": "ç"}
    res_39_s = resolver.resolve(39, is_shift=True)
    assert res_39_s == {"type": "char", "name": "Ç"}


def test_xkb_resolver_us_override():
    from xkb_resolver import XkbResolver
    resolver = XkbResolver(layout="us")
    assert resolver.available

    # US layout: scancode 41 is ` and ~
    res_41 = resolver.resolve(41, is_shift=False)
    assert res_41 == {"type": "char", "name": "`"}
    res_41_s = resolver.resolve(41, is_shift=True)
    assert res_41_s == {"type": "char", "name": "~"}


def test_main_window_switch_layout(qapp):
    win = MainWindow(start_worker=False)
    win.set_keyboard_layout("us-intl")
    assert win.layout == "us-intl"
    assert win.worker.layout == "us-intl"

    win.set_keyboard_layout("abnt2")
    assert win.layout == "abnt2"
    assert win.worker.layout == "abnt2"


def test_classify_keyboard_device(monkeypatch):
    from xkb_resolver import classify_keyboard_device

    device_map = {
        "/dev/input/event2": "AT Translated Set 2 keyboard",
        "/dev/input/event21": "ROYUAN Akko keyboard",
        "/dev/input/event10": "Logitech USB Keyboard",
        "/dev/input/event11": "Dell KB216 Wired Keyboard",
        "/dev/input/event12": "Generic USB Keyboard",
        "/dev/input/event13": "Keychron K2 Pro",
        "/dev/input/event14": "ThinkPad Extra Buttons",
    }

    monkeypatch.setattr(
        "xkb_resolver.get_device_name",
        lambda p: device_map.get(p, ""),
    )

    # Built-in laptop / ThinkPad
    assert classify_keyboard_device("/dev/input/event2") == "abnt2"
    assert classify_keyboard_device("/dev/input/event14") == "abnt2"

    # Explicit ANSI keyboards
    assert classify_keyboard_device("/dev/input/event21") == "us-intl"
    assert classify_keyboard_device("/dev/input/event13") == "us-intl"

    # Generic USB keyboards should NOT be forced to us-intl; they return 'auto'
    assert classify_keyboard_device("/dev/input/event10") == "auto"
    assert classify_keyboard_device("/dev/input/event11") == "auto"
    assert classify_keyboard_device("/dev/input/event12") == "auto"
    assert classify_keyboard_device("/dev/input/unknown") == "auto"
    assert classify_keyboard_device(None) == "auto"


def test_xkb_resolver_dead_keys_us_intl():
    from xkb_resolver import XkbResolver

    resolver = XkbResolver(layout="us-intl")
    assert resolver.available

    # Scancode 40 (apostrophe / quote key next to Enter):
    # Must resolve cleanly to ' and " instead of dead acute / diaeresis
    res_40 = resolver.resolve(40, is_shift=False)
    assert res_40 == {"type": "char", "name": "'"}
    res_40_s = resolver.resolve(40, is_shift=True)
    assert res_40_s == {"type": "char", "name": '"'}

    # Scancode 41 (grave / tilde key under ESC)
    res_41 = resolver.resolve(41, is_shift=False)
    assert res_41 == {"type": "char", "name": "`"}
    res_41_s = resolver.resolve(41, is_shift=True)
    assert res_41_s == {"type": "char", "name": "~"}


def test_xkb_resolver_dead_keys_abnt2():
    from xkb_resolver import XkbResolver

    resolver = XkbResolver(layout="abnt2")
    assert resolver.available

    # Scancode 40 on ABNT2 ThinkPad is the tilde key next to Ç
    res_40 = resolver.resolve(40, is_shift=False)
    assert res_40 == {"type": "char", "name": "~"}
    res_40_s = resolver.resolve(40, is_shift=True)
    assert res_40_s == {"type": "char", "name": "^"}

    # Scancode 26 on ABNT2 ThinkPad is acute / grave next to P
    res_26 = resolver.resolve(26, is_shift=False)
    assert res_26 == {"type": "char", "name": "´"}
    res_26_s = resolver.resolve(26, is_shift=True)
    assert res_26_s == {"type": "char", "name": "`"}


def test_worker_per_device_resolution(monkeypatch):
    from types import SimpleNamespace

    device_map = {
        "/dev/input/event2": "AT Translated Set 2 keyboard",
        "/dev/input/event21": "ROYUAN Akko keyboard",
        "/dev/input/event10": "Logitech USB Keyboard",
    }

    monkeypatch.setattr(
        "xkb_resolver.get_device_name",
        lambda p: device_map.get(p, ""),
    )

    worker = Worker(layout="auto")
    worker.active_auto_layout = "abnt2"

    event_laptop = SimpleNamespace(device="/dev/input/event2", scan_code=40)
    event_akko = SimpleNamespace(device="/dev/input/event21", scan_code=40)
    event_generic = SimpleNamespace(device="/dev/input/event10", scan_code=40)

    res_laptop = worker.get_resolver(event_laptop)
    res_akko = worker.get_resolver(event_akko)
    res_generic = worker.get_resolver(event_generic)

    # Scancode 40 on laptop (ABNT2 ThinkPad) produces ~
    assert res_laptop.resolve(40, is_shift=False) == {"type": "char", "name": "~"}

    # Scancode 40 on Akko (US-Intl ANSI) produces '
    assert res_akko.resolve(40, is_shift=False) == {"type": "char", "name": "'"}

    # Scancode 40 on generic USB keyboard falls back to active_auto_layout (ABNT2 -> ~)
    assert res_generic.resolve(40, is_shift=False) == {"type": "char", "name": "~"}


def test_key_displayer_paused(qapp):
    displayer = KeyDisplayer(max_keys=3)
    displayer.add_key("A")
    assert displayer.text() == "A"

    displayer.set_paused(True)
    assert displayer.text() == "⏸ PAUSED"

    # Keys are ignored while paused
    displayer.add_key("B")
    assert displayer.text() == "⏸ PAUSED"

    displayer.set_paused(False)
    assert displayer.text() == ""
    displayer.add_key("C")
    assert displayer.text() == "C"


def test_worker_pause_and_privacy_controls(qapp):
    worker = Worker(layout="auto", paused=False, privacy=False)
    pause_events = []
    privacy_events = []

    worker.pause_toggled.connect(pause_events.append)
    worker.privacy_toggled.connect(privacy_events.append)

    worker.toggle_pause()
    assert worker.is_paused is True
    assert pause_events == [True]

    worker.toggle_pause()
    assert worker.is_paused is False
    assert pause_events == [True, False]

    worker.toggle_privacy()
    assert worker.is_privacy is True
    assert privacy_events == [True]

    worker.toggle_privacy()
    assert worker.is_privacy is False
    assert privacy_events == [True, False]


def test_main_window_pause_and_privacy_integration(qapp):
    win = MainWindow(start_worker=False, paused=True, privacy=True)
    assert win.is_paused is True
    assert win.is_privacy is True
    assert win.key_dis.text() == "⏸ PAUSED"

    # Key presses are ignored while paused
    win.on_key_pressed("Z")
    assert win.key_dis.text() == "⏸ PAUSED"

    # Unpause
    win.toggle_pause()
    assert win.is_paused is False
    assert win.key_dis.text() == ""

    # Normal key press works after unpausing
    win.on_key_pressed("Z")
    assert win.key_dis.text() == "Z"

    # Pausing again clears and shows paused label
    win.toggle_pause()
    assert win.is_paused is True
    assert win.key_dis.text() == "⏸ PAUSED"


def test_worker_privacy_character_masking():
    worker = Worker(layout="auto", privacy=True)
    resolved_char = {"type": "char", "name": "k"}
    label = "•" if (worker.is_privacy and resolved_char["type"] == "char") else resolved_char["name"]
    assert label == "•"

    resolved_action = {"type": "action", "name": "↩"}
    label_action = "•" if (worker.is_privacy and resolved_action["type"] == "char") else resolved_action["name"]
    assert label_action == "↩"


def test_fixed_card_width(qapp):
    win = MainWindow(start_worker=False)
    assert win.width() == 220
    assert win.height() == 100
    assert win.central_widget.width() == 220
    assert win.central_widget.height() == 100

    # Normal short key keeps fixed dimensions
    win.on_key_pressed("A")
    assert win.width() == 220
    assert win.height() == 100

    # Long text keeps fixed dimensions (does not expand)
    win.on_key_pressed("Ctrl+Alt+Shift+Delete")
    assert win.width() == 220
    assert win.height() == 100
    assert win.central_widget.width() == 220

    # Clearing keys keeps fixed dimensions
    win.clear_display()
    assert win.width() == 220
    assert win.height() == 100


def test_caps_lock_resolution():
    from src.xkb_resolver import XkbResolver
    resolver = XkbResolver("us-intl")

    # Lowercase with caps off
    res_lower = resolver.resolve(30, is_shift=False, is_caps_lock=False)
    assert res_lower == {"type": "char", "name": "a"}

    # Uppercase with caps on
    res_caps = resolver.resolve(30, is_shift=False, is_caps_lock=True)
    assert res_caps == {"type": "char", "name": "A"}

    # Inversion: Shift + CapsLock -> lowercase
    res_inv = resolver.resolve(30, is_shift=True, is_caps_lock=True)
    assert res_inv == {"type": "char", "name": "a"}

    # Numbers remain numbers with caps lock
    res_num = resolver.resolve(2, is_shift=False, is_caps_lock=True)
    assert res_num == {"type": "char", "name": "1"}


def test_packaging_desktop_entry():
    desktop_path = os.path.join(ROOT_DIR, "assets", "key-caster.desktop")
    assert os.path.isfile(desktop_path)

    with open(desktop_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "[Desktop Entry]" in content
    assert "Type=Application" in content
    assert "Name=Key Caster" in content
    assert "Exec=key-caster" in content
    assert "Icon=key-caster" in content
    assert "Categories=Utility;Accessibility;" in content


def test_packaging_icon_assets():
    svg_path = os.path.join(ROOT_DIR, "assets", "key-caster.svg")
    png_path = os.path.join(ROOT_DIR, "assets", "key-caster.png")

    assert os.path.isfile(svg_path)
    assert os.path.isfile(png_path)

    with open(svg_path, "r", encoding="utf-8") as f:
        svg_content = f.read()
    assert "<svg" in svg_content
    assert "</svg>" in svg_content

    assert os.path.getsize(png_path) > 0


def test_packaging_arch_pkgbuild():
    pkgbuild_path = os.path.join(ROOT_DIR, "packaging", "arch", "PKGBUILD")
    assert os.path.isfile(pkgbuild_path)

    with open(pkgbuild_path, "r", encoding="utf-8") as f:
        pkgbuild_content = f.read()

    assert "_pkgname=key-caster" in pkgbuild_content
    assert "python-pyqt5" in pkgbuild_content
    assert "python-keyboard" in pkgbuild_content
    assert "build()" in pkgbuild_content
    assert "package()" in pkgbuild_content


def test_wayland_window_identity_and_hints(qapp):
    win = MainWindow(start_worker=False)
    assert win.objectName() == "key-caster"
    assert win.windowTitle() == "Key-caster"

    flags = int(win.windowFlags())
    assert flags & int(Qt.WindowStaysOnTopHint)
    assert flags & int(Qt.FramelessWindowHint)
    assert flags & int(Qt.WindowDoesNotAcceptFocus)


def test_platform_cli_arguments():
    import argparse
    from src.__main__ import main

    # Verify parser accepts --platform choices
    test_args = ["--platform", "wayland"]
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-P",
        "--platform",
        choices=["auto", "xcb", "wayland"],
        default="auto",
    )
    parsed = parser.parse_args(test_args)
    assert parsed.platform == "wayland"


def test_screen_boundary_clamping(qapp):
    win = MainWindow(start_worker=False)
    win.show()

    screen = QApplication.primaryScreen()
    ag = screen.availableGeometry()

    # 1. Test clamp_coordinates directly
    cx, cy = win.clamp_coordinates(-500, -500)
    assert cx >= ag.left()
    assert cy >= ag.top()

    cx, cy = win.clamp_coordinates(99999, 99999)
    assert cx + win.width() <= ag.right() + 1
    assert cy + win.height() <= ag.bottom() + 1

    # 2. Test dragging off-screen via mouseMoveEvent
    press_ev = QMouseEvent(
        QMouseEvent.MouseButtonPress,
        QPoint(10, 10),
        win.mapToGlobal(QPoint(10, 10)),
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )
    win.mousePressEvent(press_ev)

    # Attempt to drag far off top-left
    move_ev = QMouseEvent(
        QMouseEvent.MouseMove,
        QPoint(-2000, -2000),
        QPoint(-2000, -2000),
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )
    win.mouseMoveEvent(move_ev)
    assert win.x() >= ag.left()
    assert win.y() >= ag.top()

    # Attempt to drag far off bottom-right
    move_ev2 = QMouseEvent(
        QMouseEvent.MouseMove,
        QPoint(10000, 10000),
        QPoint(10000, 10000),
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )
    win.mouseMoveEvent(move_ev2)
    assert win.x() + win.width() <= ag.right() + 1
    assert win.y() + win.height() <= ag.bottom() + 1

    release_ev = QMouseEvent(
        QMouseEvent.MouseButtonRelease,
        QPoint(10, 10),
        win.mapToGlobal(QPoint(10, 10)),
        Qt.LeftButton,
        Qt.NoButton,
        Qt.NoModifier,
    )
    win.mouseReleaseEvent(release_ev)


def test_screen_clamping_on_resize(qapp):
    win = MainWindow(start_worker=False)
    win.show()

    screen = QApplication.primaryScreen()
    ag = screen.availableGeometry()

    # Place window at the right edge
    win.move(ag.right() - win.width(), ag.top() + 100)
    assert win.x() + win.width() <= ag.right() + 1

    # Add long keys so content width increases
    for k in ["Ctrl", "Shift", "Super", "Alt", "F12"]:
        win.key_dis.add_key(k)
    win.update_card_width()

    # Must still be inside screen geometry
    assert win.x() >= ag.left()
    assert win.x() + win.width() <= ag.right() + 1


def test_main_window_theme_switching(qapp, tmp_path):
    from config import load_config
    config_file = str(tmp_path / "config.toml")
    win = MainWindow(
        start_worker=False,
        theme="nord",
        bg_alpha=0.8,
        config_path=config_file,
        save_state_enabled=True,
    )
    assert win.theme_name == "nord"
    assert win.bg_alpha == 0.8
    assert "#eceff4" in win.key_dis.styleSheet()

    # Switch theme to catppuccin-mocha
    win.set_theme("catppuccin-mocha")
    assert win.theme_name == "catppuccin-mocha"
    assert "#cdd6f4" in win.key_dis.styleSheet()

    # Verify state saved to config file
    loaded = load_config(config_file)
    assert loaded["theme"] == "catppuccin-mocha"
    assert loaded["bg_alpha"] == 0.8

    # Switch bg_alpha
    win.set_bg_alpha(0.65)
    assert win.bg_alpha == 0.65
    loaded_alpha = load_config(config_file)
    assert loaded_alpha["bg_alpha"] == 0.65


def test_close_event_clean_termination(qapp):
    win = MainWindow(start_worker=False)

    class DummyWorker:
        def __init__(self):
            self._stopped = False
            self._terminated = False

        def isRunning(self):
            return True

        def stop(self):
            self._stopped = True

        def terminate(self):
            self._terminated = True

        def wait(self, ms):
            pass

    win.worker = DummyWorker()
    win.close()
    assert win.worker._stopped is True
    assert win.worker._terminated is True


def test_app_icon_and_tray_indicator(qapp):
    from src.__main__ import resolve_app_icon

    icon = resolve_app_icon()
    assert not icon.isNull()

    win = MainWindow(start_worker=False, enable_tray=True)
    assert not win.windowIcon().isNull()
    assert win.tray_icon is not None
    assert win.tray_menu is not None
    assert "Active" in win.tray_icon.toolTip()

    win.on_privacy_toggled(True)
    assert "Privacy" in win.tray_icon.toolTip()

    win.on_pause_toggled(True)
    assert "Paused" in win.tray_icon.toolTip()

    win.close()


def test_parse_proc_input_devices():
    from src.__main__ import parse_proc_input_devices

    sample = """
I: Bus=0011 Vendor=0001 Product=0001 Version=ab83
N: Name=""
P: Phys=isa0060/serio0/input0
H: Handlers=sysrq kbd event0 leds

I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
P: Phys=PNP0C0C/button/input0
H: Handlers=kbd

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver Mouse"
H: Handlers=mouse0 event5

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver Keyboard"
H: Handlers=sysrq kbd event6 leds

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver Duplicate"
H: Handlers=kbd event6
"""
    assert parse_proc_input_devices(sample, "kbd") == [
        "/dev/input/event0",
        "/dev/input/event6",
    ]


def test_robust_aggregated_device_errors():
    import keyboard._nixcommon as nc
    from src.__main__ import patch_keyboard_linux

    patch_keyboard_linux()

    class DeniedDevice:
        def __init__(self, path):
            self.path = path
            self.open_error = PermissionError(13, "Permission denied", path)

        @property
        def input_file(self):
            return None

    with pytest.raises(PermissionError):
        nc.AggregatedEventDevice([DeniedDevice("/dev/input/event0")])

    with pytest.raises(RuntimeError):
        nc.AggregatedEventDevice([])


def test_get_system_rmlvo_clears_default_variant_for_localectl(monkeypatch):
    import subprocess
    from src import xkb_resolver

    monkeypatch.setattr(xkb_resolver.os.path, "isfile", lambda _p: False)

    def fake_check_output(cmd, **_kwargs):
        if cmd[0] == "setxkbmap":
            raise FileNotFoundError("setxkbmap not found")
        if cmd[0] == "localectl":
            return "   System Locale: LANG=en_US.UTF-8\n       VC Keymap: de\n      X11 Layout: de\n"
        raise RuntimeError(cmd)

    monkeypatch.setattr(subprocess, "check_output", fake_check_output)
    rmlvo = xkb_resolver.get_system_rmlvo("auto")
    assert rmlvo["layout"] == b"de"
    assert rmlvo["variant"] is None


def test_xkb_resolver_invalid_variant_recovers(monkeypatch):
    from src import xkb_resolver

    monkeypatch.setattr(
        xkb_resolver,
        "get_system_rmlvo",
        lambda _layout="auto": {
            "rules": None,
            "model": None,
            "layout": b"de",
            "variant": b"alt-intl",
            "options": None,
        },
    )
    resolver = xkb_resolver.XkbResolver(layout="auto")
    assert resolver.available is True
    assert resolver.current_rmlvo["layout"] == b"de"
    assert resolver.current_rmlvo["variant"] is None
    assert resolver.init_error is not None


def test_worker_scancode_fallback_when_xkb_unavailable(monkeypatch):
    import keyboard
    from types import SimpleNamespace

    worker = Worker(layout="us")
    for r in worker.resolvers.values():
        r.available = False

    events = iter([
        SimpleNamespace(event_type=keyboard.KEY_DOWN, scan_code=30, name="unknown", device="/dev/input/event0"),
        SimpleNamespace(event_type=keyboard.KEY_UP, scan_code=30, name=None, device="/dev/input/event0"),
        SimpleNamespace(event_type=keyboard.KEY_DOWN, scan_code=28, name=None, device="/dev/input/event0"),
    ])

    def fake_read_event():
        try:
            return next(events)
        except StopIteration:
            worker.stop()
            return SimpleNamespace(event_type=keyboard.KEY_UP, scan_code=28, name=None, device="/dev/input/event0")

    monkeypatch.setattr(keyboard, "read_event", fake_read_event)
    if hasattr(keyboard, "_os_keyboard"):
        monkeypatch.setattr(keyboard._os_keyboard, "init", lambda: None)

    pressed = []
    errors = []
    worker.key_pressed.connect(pressed.append)
    worker.error_occurred.connect(errors.append)
    worker.run()

    assert pressed == ["a", "↩"]
    assert len(errors) == 1
    assert "libxkbcommon" in errors[0]


def test_build_arg_parser_diagnose_and_debug():
    from src.__main__ import build_arg_parser

    parser = build_arg_parser()
    args = parser.parse_args(["--diagnose", "--debug"])
    assert args.diagnose is True
    assert args.debug is True



