"""Tesseract 5 OCR adapter.

Default path is a locally installed Tesseract binary; tessdata_best is used when
present. This module is a license-safe fallback because Tesseract and the
official tessdata_best repository are Apache-2.0.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import OcrLine, OcrWord, OcrPageResult, quality_metrics

_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_CMD = "tesseract"
_DEFAULT_DATA = _ROOT / "third_party" / "tesseract" / "tessdata_best"


def command() -> str:
    return os.environ.get("ZY_V3_TESSERACT_CMD") or shutil.which("tesseract") or str(
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"))


def tessdata_dir() -> str:
    return os.environ.get("ZY_V3_TESSDATA") or str(_DEFAULT_DATA)


def selected(locale: str | None = None) -> bool:
    mode = os.environ.get("ZY_V3_OCR_ENGINE", "").strip().lower()
    if mode in ("tesseract", "tess"):
        return True
    if mode == "auto":
        loc = (locale or "").lower()
        return not (loc.startswith("zh") or loc in ("ch", "chinese"))
    return False


def available() -> bool:
    if not selected():
        return False
    cmd = command()
    if not Path(cmd).is_file() and shutil.which(cmd) is None:
        return False
    try:
        import pytesseract  # noqa: F401
        import PIL  # noqa: F401
    except Exception:
        return False
    return Path(tessdata_dir()).is_dir()


def languages(locale: str | None = None) -> str:
    loc = (locale or "").lower()
    if loc in ("zh-hant", "zh-tw", "zh-hk", "zh-mo"):
        return os.environ.get("ZY_V3_TESSERACT_LANG", "chi_tra+eng")
    if loc.startswith("zh"):
        return os.environ.get("ZY_V3_TESSERACT_LANG", "chi_sim+eng")
    return os.environ.get("ZY_V3_TESSERACT_LANG", "eng")


def _join_words(words: list[str]) -> str:
    out = ""
    for word in words:
        word = word.strip()
        if not word:
            continue
        if not out:
            out = word
            continue
        prev, cur = out[-1], word[0]
        cjk = lambda ch: "\u4e00" <= ch <= "\u9fff" or ch in "、，。；：（）"
        if cjk(prev) and cjk(cur):
            out += word
        elif prev.isdigit() and word.isdigit():
            out += word
        elif cjk(prev) and word.isdigit():
            out += word
        else:
            out += " " + word
    return out


def recognize_image(image, *, locale: str | None = None) -> list[OcrLine]:
    import pytesseract
    from pytesseract import Output

    pytesseract.pytesseract.tesseract_cmd = command()
    os.environ.setdefault("TESSDATA_PREFIX", tessdata_dir())
    config = os.environ.get("ZY_V3_TESSERACT_CONFIG", "--psm 3")
    data = pytesseract.image_to_data(
        image, lang=languages(locale), config=config,
        output_type=Output.DICT,
        nice=0,
    )
    groups: dict[tuple[int, int, int], list[int]] = {}
    for idx in range(len(data["text"])):
        text = (data["text"][idx] or "").strip()
        if not text:
            continue
        key = (int(data["block_num"][idx]), int(data["par_num"][idx]),
               int(data["line_num"][idx]))
        groups.setdefault(key, []).append(idx)
    lines: list[OcrLine] = []
    for key in sorted(groups):
        idxs = groups[key]
        words: list[OcrWord] = []
        scores: list[float] = []
        x0 = y0 = 1e18
        x1 = y1 = -1e18
        for idx in idxs:
            text = (data["text"][idx] or "").strip()
            if not text:
                continue
            left, top = float(data["left"][idx]), float(data["top"][idx])
            width, height = float(data["width"][idx]), float(data["height"][idx])
            conf = float(data["conf"][idx])
            if conf >= 0:
                scores.append(conf / 100.0)
            x0, y0 = min(x0, left), min(y0, top)
            x1, y1 = max(x1, left + width), max(y1, top + height)
            words.append(OcrWord(text=text, rect=(left, top, left + width, top + height)))
        if not words:
            continue
        lines.append(OcrLine(text=_join_words([w.text for w in words]),
                             rect=(x0, y0, x1, y1),
                             score=sum(scores) / len(scores) if scores else 0.0,
                             words=words))
    return lines


def page_result(image, *, locale: str | None = None,
                scale: float = 1.0, rotation: int = 0) -> OcrPageResult:
    lines = recognize_image(image, locale=locale)
    mean_score, low_conf_ratio = quality_metrics(lines)
    return OcrPageResult(lines=lines, scale=scale, mean_score=mean_score,
                         low_conf_ratio=low_conf_ratio, rotation=rotation)
