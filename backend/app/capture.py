from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import io
import os
from dataclasses import dataclass
from typing import Optional

import mss
import numpy as np
from PIL import Image

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Enable DPI awareness so window coordinates match physical pixels on Windows
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
GW_HWNDNEXT = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9

IGNORED_TITLES = {
    "",
    "eigRead",
    "eigRead Highlight Overlay",
    "Loudr",
    "Program Manager",
    "Windows Input Experience",
    "Task Switching",
}


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


@dataclass
class WindowTarget:
    hwnd: int
    title: str
    left: int
    top: int
    width: int
    height: int
    process_name: str = ""


def _get_window_process_name(hwnd: int) -> str:
    try:
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not hproc:
            return ""
        try:
            size = wintypes.DWORD(260)
            buf = ctypes.create_unicode_buffer(260)
            if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value).lower()
        finally:
            kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return ""


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def _get_window_rect(hwnd: int) -> Optional[RECT]:
    rect = RECT()
    try:
        dwmapi = ctypes.windll.dwmapi
        res = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if res == 0 and rect.right > rect.left and rect.bottom > rect.top:
            return rect
    except Exception:
        pass
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        if rect.right > rect.left and rect.bottom > rect.top:
            return rect
    return None


def _is_candidate_window(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if ex_style & WS_EX_TOOLWINDOW:
        return False
    title = _get_window_title(hwnd)
    if not title or title in IGNORED_TITLES or title.startswith(("eigRead", "Loudr")):
        return False
    rect = _get_window_rect(hwnd)
    if not rect:
        return False
    if (rect.right - rect.left) < 250 or (rect.bottom - rect.top) < 200:
        return False
    return True


def get_window_target_by_hwnd(hwnd: int) -> Optional[WindowTarget]:
    """Return a WindowTarget for a specific HWND if it is a valid, visible non-Loudr window."""
    if not _is_candidate_window(hwnd):
        return None
    rect = _get_window_rect(hwnd)
    if not rect:
        return None
    return WindowTarget(
        hwnd=hwnd,
        title=_get_window_title(hwnd),
        left=rect.left,
        top=rect.top,
        width=rect.right - rect.left,
        height=rect.bottom - rect.top,
        process_name=_get_window_process_name(hwnd),
    )


def list_candidate_windows(limit: int = 15) -> list[WindowTarget]:
    """Return all visible non-Loudr application windows in Z-order (topmost first)."""
    results: list[WindowTarget] = []
    seen_hwnds: set[int] = set()
    curr = user32.GetTopWindow(0)
    while curr and len(results) < limit:
        if curr not in seen_hwnds:
            cand = get_window_target_by_hwnd(curr)
            if cand:
                seen_hwnds.add(curr)
                results.append(cand)
        curr = user32.GetWindow(curr, GW_HWNDNEXT)
    return results


def find_target_window(preferred_hwnd: Optional[int] = None) -> Optional[WindowTarget]:
    """
    Find the best readable window on screen.
    If preferred_hwnd is still valid and visible, ALWAYS stay locked on it.
    Otherwise pick the topmost non-Loudr visible application window in Z-order.
    """
    if preferred_hwnd:
        locked = get_window_target_by_hwnd(preferred_hwnd)
        if locked:
            return locked

    hwnd = user32.GetForegroundWindow()
    fg = get_window_target_by_hwnd(hwnd)
    if fg:
        return fg

    # Walk Z-order from top to find the window right beneath Loudr's floating player
    curr = user32.GetTopWindow(0)
    while curr:
        cand = get_window_target_by_hwnd(curr)
        if cand:
            return cand
        curr = user32.GetWindow(curr, GW_HWNDNEXT)

    return None


def capture_window(target: WindowTarget, max_width: int = 1400) -> tuple[Image.Image, str]:
    """
    Capture the target window region using mss, downscale if needed for fast VLM inference,
    and return (PIL.Image, base64_jpeg_string).
    """
    with mss.mss() as sct:
        # Clamp region to the virtual desktop bounds
        vmon = sct.monitors[0]
        left = max(target.left, vmon["left"])
        top = max(target.top, vmon["top"])
        right = min(target.left + target.width, vmon["left"] + vmon["width"])
        bottom = min(target.top + target.height, vmon["top"] + vmon["height"])

        width = max(1, right - left)
        height = max(1, bottom - top)

        shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    if img.width > max_width:
        ratio = max_width / float(img.width)
        new_size = (max_width, max(1, int(img.height * ratio)))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return img, b64


def images_are_nearly_identical(img_a: Image.Image, img_b: Image.Image, threshold: float = 2.0) -> bool:
    """
    Fast mean-absolute-pixel-difference check to detect when scrolling hit the bottom
    of a document (screen didn't move).
    """
    a = np.asarray(img_a.resize((160, 120)), dtype=np.float32)
    b = np.asarray(img_b.resize((160, 120)), dtype=np.float32)
    diff = float(np.mean(np.abs(a - b)))
    return diff < threshold
