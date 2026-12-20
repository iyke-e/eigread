from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .capture import WindowTarget
from .stitcher import normalize_key


@dataclass
class OCRLine:
    text: str
    norm: str
    words: set[str]
    x: int       # Physical screen X
    y: int       # Physical screen Y
    width: int   # Physical width
    height: int  # Physical height
    rel_x1: float = 0.0
    rel_x2: float = 1.0
    rel_y1: float = 0.0
    rel_y2: float = 1.0


def shift_lines_vertical(lines: list[OCRLine], dy: int) -> None:
    """Shift all OCR lines vertically in place when the viewport scrolls."""
    if dy == 0:
        return
    for ln in lines:
        ln.y += dy


class OCREngine:
    """Thread-safe RapidOCR ONNX wrapper that extracts screen-mapped OCRLine items."""

    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()
        self._available = True

    def warm_up(self) -> None:
        """Eagerly load ONNX OCR weights in a background thread."""
        self._get_engine()

    def _get_engine(self):
        if not self._available:
            return None
        with self._lock:
            if self._engine is None:
                try:
                    from rapidocr import RapidOCR

                    self._engine = RapidOCR()
                except Exception:
                    self._available = False
                    return None
            return self._engine

    def scan_lines(self, img: Image.Image, target: WindowTarget) -> list[OCRLine]:
        engine = self._get_engine()
        if engine is None:
            return []

        arr = np.asarray(img)
        try:
            res = engine(arr)
        except Exception:
            return []

        boxes = getattr(res, "boxes", None)
        txts = getattr(res, "txts", None)
        if boxes is None or txts is None or len(txts) == 0:
            return []

        img_w = float(max(1, img.width))
        img_h = float(max(1, img.height))
        scale_x = target.width / img_w
        scale_y = target.height / img_h

        lines: list[OCRLine] = []
        for box, txt in zip(boxes, txts):
            if not txt or not str(txt).strip():
                continue
            pts = np.asarray(box, dtype=np.float32)
            x1 = float(np.min(pts[:, 0]))
            y1 = float(np.min(pts[:, 1]))
            x2 = float(np.max(pts[:, 0]))
            y2 = float(np.max(pts[:, 1]))

            rel_y1 = y1 / img_h
            rel_y2 = y2 / img_h
            rel_x1 = x1 / img_w
            rel_x2 = x2 / img_w

            # Drop top window title/tab chrome and extreme bottom taskbar strip
            if rel_y1 < 0.06 or rel_y2 > 0.98:
                continue

            clean_txt = str(txt).strip()
            norm = normalize_key(clean_txt)
            if not norm:
                continue

            lines.append(
                OCRLine(
                    text=clean_txt,
                    norm=norm,
                    words={w for w in norm.split() if len(w) >= 2},
                    x=int(target.left + x1 * scale_x),
                    y=int(target.top + y1 * scale_y),
                    width=max(8, int((x2 - x1) * scale_x)),
                    height=max(8, int((y2 - y1) * scale_y)),
                    rel_x1=rel_x1,
                    rel_x2=rel_x2,
                    rel_y1=rel_y1,
                    rel_y2=rel_y2,
                )
            )

        lines.sort(key=lambda ln: (ln.y // 16, ln.x))
        return lines
