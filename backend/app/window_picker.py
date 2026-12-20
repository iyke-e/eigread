from __future__ import annotations

import ctypes
import threading
import time
from typing import Optional

from .capture import WindowTarget, get_window_target_by_hwnd

user32 = ctypes.windll.user32

VK_LBUTTON = 0x01
VK_ESCAPE = 0x1B
GA_ROOT = 2


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class WindowPicker:
    """
    On-demand single-click window picker (triggered by clicking the Crosshair icon
    in Loudr). Runs ONLY while picking (zero idle CPU), waits for the user to
    single-click any non-Loudr window, and returns that WindowTarget (or None on Esc/timeout).
    """

    def __init__(self) -> None:
        self._cancel_event = threading.Event()
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def cancel(self) -> None:
        self._cancel_event.set()

    def pick_blocking(self, timeout_sec: float = 20.0) -> Optional[WindowTarget]:
        self._cancel_event.clear()
        self._active = True
        try:
            deadline = time.monotonic() + timeout_sec

            # 1. Wait until the click on the Crosshair button itself is released
            while not self._cancel_event.is_set() and time.monotonic() < deadline:
                if not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000):
                    break
                time.sleep(0.015)

            time.sleep(0.08)
            was_down = False

            # 2. Wait for the very next single left-click on any non-Loudr window
            while not self._cancel_event.is_set() and time.monotonic() < deadline:
                if user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000:
                    return None

                is_down = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
                if is_down and not was_down:
                    pt = POINT()
                    if user32.GetCursorPos(ctypes.byref(pt)):
                        hwnd = user32.WindowFromPoint(pt)
                        root_hwnd = user32.GetAncestor(hwnd, GA_ROOT) if hwnd else 0
                        if root_hwnd:
                            target = get_window_target_by_hwnd(root_hwnd)
                            if target:
                                return target
                            # Clicked on Loudr itself (e.g. clicking Crosshair again to cancel)
                            return None

                was_down = is_down
                time.sleep(0.015)

            return None
        finally:
            self._active = False
