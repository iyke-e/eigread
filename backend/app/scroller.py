from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import threading
import time

import cv2
import numpy as np
from PIL import Image

from .capture import WindowTarget

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_WHEEL = 0x0800
KEYEVENTF_KEYUP = 0x0002
WHEEL_DELTA = 120

WH_MOUSE_LL = 14
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
WM_QUIT = 0x0012
VK_NEXT = 0x22  # Page Down
VK_DOWN = 0x28  # Down Arrow
GA_ROOT = 2

# Signature stamped on eigRead's own SendInput wheel events so ScrollInputLock allows them
# while blocking accidental user wheel/trackpad scrolling over the reading window.
EIGREAD_SCROLL_MAGIC = 0x0E167EAD

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


LowLevelMouseProc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUT_UNION),
    ]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostMessageW.restype = wintypes.BOOL
user32.WindowFromPoint.argtypes = (POINT,)
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = ()
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetWindowsHookExW.argtypes = (ctypes.c_int, LowLevelMouseProc, wintypes.HINSTANCE, wintypes.DWORD)
user32.SetWindowsHookExW.restype = wintypes.HANDLE
user32.UnhookWindowsHookEx.argtypes = (wintypes.HANDLE,)
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.CallNextHookEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
user32.GetMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = ()
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class ScrollInputLock:
    """
    Low-level Win32 mouse-wheel lock active ONLY while eigRead is actively reading.
    - Blocks accidental user mouse-wheel / touchpad scrolling over the locked reading window
      so the user never disturbs eigRead's teleprompter position.
    - Allows eigRead's own SendInput wheel events (tagged with EIGREAD_SCROLL_MAGIC).
    - Leaves clicks, cursor movement, keyboard, and scrolling other windows untouched.
    - Releases immediately on Pause, Stop, Idle, or Error.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._target_hwnd: int = 0
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._active = False

    @property
    def is_locked(self) -> bool:
        return self._active

    def acquire(self, target_hwnd: int) -> None:
        with self._lock:
            self._target_hwnd = int(target_hwnd)
            if self._active:
                return
            self._ready.clear()
            self._active = True
            self._thread = threading.Thread(
                target=self._hook_loop,
                name="eigread-scroll-lock",
                daemon=True,
            )
            self._thread.start()
        self._ready.wait(timeout=0.5)

    def update_target(self, target_hwnd: int) -> None:
        self._target_hwnd = int(target_hwnd)

    def release(self) -> None:
        with self._lock:
            if not self._active:
                return
            self._active = False
            tid = self._thread_id
            thread = self._thread
            self._thread = None
            self._thread_id = 0
        if tid:
            try:
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if thread and thread.is_alive():
            thread.join(timeout=0.5)

    def _should_block_wheel(self, info: MSLLHOOKSTRUCT) -> bool:
        if not self._active or self._target_hwnd == 0:
            return False
        if info.dwExtraInfo == EIGREAD_SCROLL_MAGIC:
            return False
        pt_hwnd = user32.WindowFromPoint(info.pt)
        pt_root = user32.GetAncestor(pt_hwnd, GA_ROOT) if pt_hwnd else 0
        if pt_root == self._target_hwnd:
            return True
        fg_hwnd = user32.GetForegroundWindow()
        fg_root = user32.GetAncestor(fg_hwnd, GA_ROOT) if fg_hwnd else 0
        return fg_root == self._target_hwnd and pt_root == fg_root

    def _hook_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        hook_handle: int = 0

        @LowLevelMouseProc
        def _proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0 and w_param in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
                try:
                    info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    if self._should_block_wheel(info):
                        return 1
                except Exception:
                    pass
            return user32.CallNextHookEx(hook_handle, n_code, w_param, l_param)

        hook_handle = user32.SetWindowsHookExW(WH_MOUSE_LL, _proc, 0, 0)
        self._ready.set()
        if not hook_handle:
            self._active = False
            return

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) > 0:
                if not self._active:
                    break
        finally:
            user32.UnhookWindowsHookEx(hook_handle)


def _send_wheel_input(delta: int) -> bool:
    inp = INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(
            dx=0,
            dy=0,
            mouseData=ctypes.c_uint32(delta).value,
            dwFlags=MOUSEEVENTF_WHEEL,
            time=0,
            dwExtraInfo=EIGREAD_SCROLL_MAGIC,
        ),
    )
    return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1


def _send_key_tap(vk: int) -> None:
    down = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0))
    up = INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0),
    )
    arr = (INPUT * 2)(down, up)
    user32.SendInput(2, arr, ctypes.sizeof(INPUT))


def _make_wheel_wparam(delta: int) -> int:
    return ((delta & 0xFFFF) << 16)


def _make_lparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _find_visible_point_in_target(target: WindowTarget, context: str = "general") -> tuple[int, int, int]:
    if context in ("chat", "email"):
        candidates = [
            (target.left + int(target.width * 0.68), target.top + int(target.height * 0.55)),
            (target.left + int(target.width * 0.62), target.top + int(target.height * 0.65)),
            (target.left + int(target.width * 0.72), target.top + int(target.height * 0.45)),
        ]
    else:
        candidates = [
            (target.left + int(target.width * 0.45), target.top + int(target.height * 0.55)),
            (target.left + int(target.width * 0.35), target.top + int(target.height * 0.65)),
            (target.left + int(target.width * 0.50), target.top + int(target.height * 0.50)),
            (target.left + int(target.width * 0.25), target.top + int(target.height * 0.45)),
        ]
    for cx, cy in candidates:
        pt = POINT(cx, cy)
        hwnd = user32.WindowFromPoint(pt)
        if hwnd and user32.GetAncestor(hwnd, GA_ROOT) == target.hwnd:
            return cx, cy, hwnd
    return candidates[0][0], candidates[0][1], target.hwnd


def measure_vertical_scroll_px(
    img_before: Image.Image,
    img_after: Image.Image,
    target_height: int,
) -> tuple[int, float]:
    """
    Ultra-fast (~8ms) OpenCV template matcher that measures the EXACT vertical pixel shift
    of page content on screen between two captures:
    - Returns `(dy_physical_px, confidence)`:
      - `dy < 0`: content moved UP on screen (document scrolled DOWN / forward).
      - `dy > 0`: content moved DOWN on screen (user scrolled UP / backward).
      - `dy == 0`: no vertical movement (or confidence too low).
    Used BOTH to keep word highlights locked onto text when you scroll manually AND to
    verify gentle auto-scrolling!
    """
    w, h = img_before.size
    if w < 100 or h < 100:
        return 0, 0.0

    # Crop central 64% x 76% reading area (avoids static toolbars/sidebars)
    x1, x2 = int(w * 0.18), int(w * 0.82)
    y1, y2 = int(h * 0.12), int(h * 0.88)
    crop_h = max(1, y2 - y1)

    thumb_w = 128
    thumb_h = 192
    a = np.asarray(img_before.crop((x1, y1, x2, y2)).convert("L").resize((thumb_w, thumb_h)), dtype=np.uint8)
    b = np.asarray(img_after.crop((x1, y1, x2, y2)).convert("L").resize((thumb_w, thumb_h)), dtype=np.uint8)

    if float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32)))) < 1.2:
        return 0, 1.0

    # Avoid flat uniform blank pages where template matching has no texture
    if float(np.std(a)) < 6.0 or float(np.std(b)) < 6.0:
        return 0, 0.0

    # Take a middle strip (rows 48..144) from `a` and find its exact vertical location in `b`
    t_top, t_bot = 48, 144
    template = a[t_top:t_bot, :]
    res = cv2.matchTemplate(b, template, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)

    if max_val < 0.72:
        return 0, float(max_val)

    best_y = int(max_loc[1])
    shift_thumb = best_y - t_top  # negative = moved UP (scrolled down), positive = moved DOWN (scrolled up)
    if abs(shift_thumb) < 1:
        return 0, float(max_val)

    # Convert thumbnail pixels -> captured image pixels -> physical screen pixels
    img_px_per_thumb = crop_h / float(thumb_h)
    phys_per_img = target_height / float(max(1, h))
    dy_phys = int(round(shift_thumb * img_px_per_thumb * phys_per_img))
    return dy_phys, float(max_val)


def detect_visual_scroll_direction(img_before: Image.Image, img_after: Image.Image) -> str:
    dy, conf = measure_vertical_scroll_px(img_before, img_after, img_before.height)
    if conf >= 0.72 and abs(dy) >= 6:
        return "down" if dy < 0 else "up"

    w, h = img_before.size
    box = (int(w * 0.18), int(h * 0.12), int(w * 0.82), int(h * 0.88))
    a = np.asarray(img_before.crop(box).convert("L").resize((96, 128)), dtype=np.float32)
    b = np.asarray(img_after.crop(box).convert("L").resize((96, 128)), dtype=np.float32)
    if float(np.mean(np.abs(a - b))) < 1.5:
        return "none"
    return "down"


def _user_is_holding_mouse() -> bool:
    """Return True if the user is actively clicking/dragging (never hijack their cursor!)."""
    return bool((user32.GetAsyncKeyState(0x01) & 0x8000) or (user32.GetAsyncKeyState(0x02) & 0x8000))


def scroll_window_down(
    target: WindowTarget,
    notches: int = 3,
    invert: bool = True,
    context: str = "general",
) -> None:
    """
    Smooth incremental scroll (small-small wheel ticks) over the active content pane.
    If the user is actively clicking/dragging, falls back to PostMessageW so their
    mouse cursor is never yanked mid-click.
    """
    orig = POINT()
    has_orig = bool(user32.GetCursorPos(ctypes.byref(orig)))
    cx, cy, child_hwnd = _find_visible_point_in_target(target, context=context)
    target_visible_at_point = user32.GetAncestor(child_hwnd, GA_ROOT) == target.hwnd

    ticks = max(1, notches)
    step = WHEEL_DELTA if invert else -WHEEL_DELTA

    if target_visible_at_point and not _user_is_holding_mouse():
        try:
            user32.SetCursorPos(cx, cy)
            time.sleep(0.015)
            for _ in range(ticks):
                _send_wheel_input(step)
                time.sleep(0.022)
        finally:
            if has_orig:
                time.sleep(0.015)
                user32.SetCursorPos(orig.x, orig.y)
    else:
        wparam = _make_wheel_wparam(step)
        lparam = _make_lparam(cx, cy)
        for _ in range(ticks):
            user32.PostMessageW(child_hwnd, WM_MOUSEWHEEL, wparam, lparam)
            time.sleep(0.022)


def scroll_gentle_keys_down(target: WindowTarget, taps: int = 4) -> None:
    """
    Gentle fallback scroll using Down Arrow keys (small smooth movement — NOT a giant Page Down!).
    Always moves strictly forward regardless of mouse/touchpad scroll inversion.
    """
    try:
        user32.SetForegroundWindow(target.hwnd)
        time.sleep(0.05)
        for _ in range(max(1, taps)):
            _send_key_tap(VK_DOWN)
            time.sleep(0.025)
    except Exception:
        pass


def scroll_window_down_strong(target: WindowTarget, notches: int = 8, invert: bool = True) -> None:
    """Guaranteed forward advance used only when skipping blank/white pages."""
    try:
        user32.SetForegroundWindow(target.hwnd)
        time.sleep(0.06)
        _send_key_tap(VK_NEXT)
        time.sleep(0.05)
    except Exception:
        scroll_window_down(target, notches=max(10, notches), invert=invert)


def advance_page_down(target: WindowTarget) -> None:
    """Fast Page Down tap used when crossing empty white pages."""
    user32.SetForegroundWindow(target.hwnd)
    time.sleep(0.06)
    _send_key_tap(VK_NEXT)
    time.sleep(0.05)
