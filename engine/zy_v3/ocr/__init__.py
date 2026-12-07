"""离线 OCR（RapidOCR / ONNX Runtime，Apache-2.0）。

设计（v3.2）：

* **单例 + 锁**：进程内只保留一个共享 ``RapidOCR`` 引擎，推理时加锁
  （RapidOCR/ONNX Runtime 实例不允许并发调用）。``ZY_V3_OCR=0`` 可禁用（fail-closed 测试用）。
* **旋转页补偿**：``/Rotate`` 页先 ``page.set_rotation(0)`` 再 ``page.render``，得到**未旋转**
  位图；OCR 框（像素、原点左上）可直接映射回未旋转页面坐标（原点左下、pt）::

      x_pt = bbox_x0 + x / scale
      y_pt = bbox_y1 - y / scale

  渲染完恢复原 rotation（仅内存态，不 save，不会写回文件）。
* **质量指标**：:class:`OcrPageResult` 带 ``mean_score`` / ``low_conf_ratio``；低质量只标记
  （ingest 写 ``ocr_low_quality_pages`` + ``review_required``），不在这里拒绝文档。
* **分块并行**：:func:`ocr_pdf_pages` 支持 ``workers``（缺省读 ``ZY_V3_OCR_WORKERS``，默认 1）。
  串行用共享单例引擎；并行用线程池 + **每线程独立引擎**（内存随线程数增长，上限
  :data:`MAX_WORKERS`），且 PDFium 页面访问统一加锁串行化（PDFium 非线程安全），
  OCR 推理在锁外并发。结果按页号返回，文本与串行一致。
* 只接受 PIL.Image / 路径 / PDF 页；不联网。RapidOCR 模型随包/本机缓存，首次加载只读本地文件。

坐标约定：:class:`OcrLine.rect` 一律是**像素坐标、原点左上**；PDF 页的 ``rotation`` 是
渲染前原始 ``/Rotate`` 值（顺时针角度，0/90/180/270）。
"""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import V3Error

#: PDF 渲染默认 DPI（与 v3.1 行为一致）
DEFAULT_DPI = 200
#: PDF pt -> inch 换算基数
_DPI_BASE = 72.0

#: 繁体中文识别模型（RapidOCR PP-OCRv3 cht mobile，Apache-2.0，随包）
_CHT_DIR = Path(__file__).resolve().parent.parent / "models" / "ocr" / "chinese_cht"
_CHT_MODEL = _CHT_DIR / "chinese_cht_PP-OCRv3_rec_mobile.onnx"
_CHT_DICT = _CHT_DIR / "chinese_cht_dict.txt"
_V5_DIR = Path(__file__).resolve().parent.parent / "models" / "ocr" / "ppocrv5_server"
_V5_DET = _V5_DIR / "det.onnx"
_V5_REC = _V5_DIR / "rec.onnx"
_V5_DICT = _V5_DIR / "dict.txt"

LANG_CH = "ch"
LANG_CHT = "chinese_cht"

#: 单行“低置信”阈值（RapidOCR score ∈ [0, 1]）
LOW_CONF_SCORE = 0.6
#: 页级低质量阈值：平均分低于此值
LOW_QUALITY_MEAN_SCORE = 0.6
#: 页级低质量阈值：低置信行占比高于此值
LOW_QUALITY_LOW_CONF_RATIO = 0.3
#: 并行 worker 上限（每线程一个 ONNX 引擎，内存随线程数线性增长）
MAX_WORKERS = 8


class OcrUnavailable(V3Error):
    code = "ocr_unavailable"


@dataclass
class OcrWord:
    text: str
    rect: tuple[float, float, float, float]
    start: int = 0
    end: int = 0


@dataclass
class OcrLine:
    text: str
    rect: tuple[float, float, float, float]  # x0, y0, x1, y1（像素，原点左上）
    score: float = 0.0
    words: list[OcrWord] = field(default_factory=list)


@dataclass
class OcrPageResult:
    """一页 PDF 的 OCR 结果与质量指标。

    Attributes:
        lines: OCR 文本行（像素坐标、原点左上；对应**未旋转**位图）。
        scale: 渲染缩放（``dpi / 72``）；像素 -> pt 用 ``pixel / scale``。
        mean_score: 所有行的平均置信度；无行时为 0.0。
        low_conf_ratio: ``score < 0.6`` 的行占比；无行时为 0.0。
        rotation: 渲染前的原始 ``/Rotate``（0/90/180/270）。
        error: 该页 OCR 失败原因（渲染/推理失败时非空；正常为空字符串）。
    """

    lines: list[OcrLine] = field(default_factory=list)
    scale: float = 1.0
    mean_score: float = 0.0
    low_conf_ratio: float = 0.0
    rotation: int = 0
    error: str = ""


# ────────────────────────────── 引擎（单例 + 锁） ──────────────────────────────

def resolve_lang(locale: str | None = None) -> str:
    """locale -> OCR 语言。zh-Hant/zh-TW/zh-HK/zh-MO 用 chinese_cht，其余用 ch。

    环境变量 ``ZY_V3_OCR_LANG``（ch|chinese_cht）可强制覆盖，便于 A/B 评测。
    """
    forced = (os.environ.get("ZY_V3_OCR_LANG") or "").strip().lower()
    if forced in (LANG_CH, "chinese_cht", "cht"):
        return LANG_CHT if forced != LANG_CH else LANG_CH
    # 默认 auto：一律用 PP-OCRv6 ch rec（实测已能识别繁体，且 100 份
    # 繁体语料 CER 0.0003 vs chinese_cht 0.0126）。需要 cht 时显式
    # ZY_V3_OCR_LANG=chinese_cht；不按 locale 自动切换，避免质量回退。
    return LANG_CH


def _cht_available() -> bool:
    return _CHT_MODEL.is_file()


_ENGINES: dict[str, object] = {}
#: 保护共享引擎的创建与**推理**（RapidOCR 单例不能并发调用）
_ENGINE_LOCK = threading.Lock()

#: PDFium 非线程安全：页面打开 / 渲染 / 关闭统一串行化
_PDFIUM_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("ZY_V3_OCR", "1") != "0"


def available(locale: str | None = None) -> bool:
    if not enabled():
        return False
    try:
        from . import tesseract_engine
        if tesseract_engine.selected(locale):
            return tesseract_engine.available()
    except Exception:
        pass
    try:
        import rapidocr  # noqa: F401
    except Exception:
        return False
    lang = resolve_lang(locale)
    if lang == LANG_CHT and not _cht_available():
        return False
    return True


def _create_engine(lang: str = LANG_CH):
    """创建一个独立的 RapidOCR 引擎（并行模式下每线程一个）。"""
    if not enabled():
        raise OcrUnavailable("OCR disabled by ZY_V3_OCR=0")
    try:
        from rapidocr import RapidOCR
    except Exception as exc:  # pragma: no cover - 依赖缺失
        raise OcrUnavailable(f"rapidocr not available: {exc}") from exc
    try:
        if lang == LANG_CHT:
            if not _cht_available():
                raise OcrUnavailable(
                    "chinese_cht OCR model is missing "
                    f"({_CHT_MODEL}); reinstall the package or bundle the model")
            from rapidocr.utils.typings import LangRec, ModelType, OCRVersion
            return RapidOCR(params={
                "Global.return_word_box": True,
                "Rec.lang_type": LangRec.CHINESE_CHT,
                "Rec.model_type": ModelType.MOBILE,
                "Rec.ocr_version": OCRVersion.PPOCRV4,
                "Rec.model_path": str(_CHT_MODEL),
            })
        profile = (os.environ.get("ZY_V3_OCR_PROFILE") or "v6").strip().lower()
        if profile in ("v5", "ppocrv5") and _V5_DET.is_file() and _V5_REC.is_file() and _V5_DICT.is_file():
            return RapidOCR(params={
                "Global.return_word_box": True,
                "Global.log_level": "error",
                "Det.model_path": str(_V5_DET),
                "Rec.model_path": str(_V5_REC),
                "Rec.rec_keys_path": str(_V5_DICT),
            })
        return RapidOCR(params={"Global.return_word_box": True})
    except OcrUnavailable:
        raise
    except Exception as exc:  # pragma: no cover - 模型/运行时初始化失败
        raise OcrUnavailable(
            f"RapidOCR init failed ({lang}): {type(exc).__name__}: {exc}"
        ) from exc


def _engine(locale: str | None = None):
    """返回进程内共享引擎（懒加载；推理时由调用方持 :data:`_ENGINE_LOCK`）。"""
    lang = resolve_lang(locale)
    engine = _ENGINES.get(lang)
    if engine is not None:
        return engine
    if not enabled():
        raise OcrUnavailable("OCR disabled by ZY_V3_OCR=0")
    with _ENGINE_LOCK:
        engine = _ENGINES.get(lang)
        if engine is None:
            engine = _create_engine(lang)
            _ENGINES[lang] = engine
    return engine


def _release_engine() -> None:
    """丢弃共享引擎（测试/热重载用；不主动 close，交给 GC）。"""
    with _ENGINE_LOCK:
        _ENGINES.clear()


class _EnginePool:
    """并行 OCR 的每线程引擎池。

    RapidOCR 实例不能跨线程并发调用，因此每个工作线程持有自己的引擎；
    同一线程的多个分块复用同一引擎。批处理结束后 :meth:`close` 释放引用。
    """

    def __init__(self, lang: str = LANG_CH) -> None:
        self.lang = lang
        self._lock = threading.Lock()
        self._engines: dict[int, object] = {}

    def get(self):
        ident = threading.get_ident()
        with self._lock:
            engine = self._engines.get(ident)
        if engine is not None:
            return engine
        engine = _create_engine(self.lang)
        with self._lock:
            existing = self._engines.get(ident)
            if existing is not None:  # 同线程理论上串行，防御性处理
                return existing
            self._engines[ident] = engine
        return engine

    def close(self) -> None:
        with self._lock:
            engines = list(self._engines.values())
            self._engines.clear()
        del engines  # 显式丢弃引用，尽快释放 ONNX 会话内存


# ────────────────────────────── OCR 基础调用 ──────────────────────────────

def _to_lines(result) -> list[OcrLine]:
    boxes = getattr(result, "boxes", None)
    txts = getattr(result, "txts", None) or ()
    scores = getattr(result, "scores", None) or ()
    word_results = getattr(result, "word_results", None) or ()
    lines: list[OcrLine] = []
    if boxes is None:
        return lines
    for idx, box in enumerate(boxes):
        text = str(txts[idx]) if idx < len(txts) else ""
        if not text.strip():
            continue
        try:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
        except Exception:
            continue
        words: list[OcrWord] = []
        raw_words = word_results[idx] if idx < len(word_results) else ()
        cursor = 0
        for item in raw_words:
            try:
                wtext, _wscore, wbox = item
                wxs = [float(q[0]) for q in wbox]
                wys = [float(q[1]) for q in wbox]
            except Exception:
                continue
            wtext = str(wtext)
            start = text.find(wtext, cursor)
            if start < 0:
                start = cursor
            end = start + len(wtext)
            words.append(OcrWord(wtext, (min(wxs), min(wys), max(wxs), max(wys)),
                                  start, end))
            cursor = end
        lines.append(OcrLine(text=text,
                             rect=(min(xs), min(ys), max(xs), max(ys)),
                             score=float(scores[idx]) if idx < len(scores) else 0.0,
                             words=words))
    return lines


def _as_array(image):
    import numpy as np
    if hasattr(image, "convert"):
        return np.asarray(image.convert("RGB"))
    return image


def warmup(locale: str | None = None) -> None:
    """Load the shared OCR engine once (batch worker / daemon warm start)."""
    _engine(locale)


def ocr_image(image, *, locale: str | None = None) -> list[OcrLine]:
    """对 PIL.Image 做 OCR；返回像素坐标（原点左上）。"""
    from . import tesseract_engine
    if tesseract_engine.selected(locale):
        if not tesseract_engine.available():
            raise OcrUnavailable("tesseract OCR requested but unavailable")
        return tesseract_engine.recognize_image(image, locale=locale)
    engine = _engine(locale)
    array = _as_array(image)
    # 共享引擎推理串行化（RapidOCR 单例不能并发调用）
    with _ENGINE_LOCK:
        result = engine(array)
    return _to_lines(result)


def ocr_path(path: str, *, locale: str | None = None) -> list[OcrLine]:
    from . import tesseract_engine
    if tesseract_engine.selected(locale):
        from PIL import Image
        with Image.open(path) as image:
            return ocr_image(image, locale=locale)
    engine = _engine(locale)
    with _ENGINE_LOCK:
        result = engine(str(path))
    return _to_lines(result)


# ────────────────────────────── 质量指标 ──────────────────────────────

def quality_metrics(lines: list[OcrLine]) -> tuple[float, float]:
    """返回 ``(mean_score, low_conf_ratio)``；无行时为 ``(0.0, 0.0)``。"""
    if not lines:
        return 0.0, 0.0
    scores = [float(line.score) for line in lines]
    mean_score = sum(scores) / len(scores)
    low_conf_ratio = sum(1 for score in scores if score < LOW_CONF_SCORE) / len(scores)
    return mean_score, low_conf_ratio


def is_low_quality(result: OcrPageResult) -> bool:
    """按页级阈值判断是否需要人工复核。

    - ``mean_score < 0.6`` 或 ``low_conf_ratio > 0.3`` 或该页 OCR 失败 -> True；
    - 只做标记，不在这里拒绝文档（pipeline/coverage 决定）。
    """
    if result.error:
        return True
    return (result.mean_score < LOW_QUALITY_MEAN_SCORE
            or result.low_conf_ratio > LOW_QUALITY_LOW_CONF_RATIO)


def _dpi_scale(dpi: float) -> float:
    try:
        value = float(dpi)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid dpi: {dpi!r}") from exc
    if not value > 0:
        raise ValueError(f"dpi must be > 0, got {value!r}")
    return value / _DPI_BASE


# ────────────────────────────── PDF 渲染（旋转补偿） ──────────────────────────────

def _close_quietly(obj) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # pragma: no cover - 释放失败不影响结果
            pass


def _render_unrotated(page, scale: float):
    """渲染**未旋转**位图，返回 ``(PIL.Image, rotation)``。

    旋转页先 ``set_rotation(0)`` 再 render；``finally`` 恢复原 rotation，保证
    调用方持有的 pdfium 文档页面状态不被改变（也不会写回文件）。
    """
    rotation = int(page.get_rotation())
    if rotation not in (0, 90, 180, 270):
        rotation = 0
    bitmap = None
    if rotation:
        page.set_rotation(0)
    try:
        bitmap = page.render(scale=scale)
        # to_pil() 对 BGR 位图会走 copy，但显式 copy 保证 close 后像素仍可用。
        image = bitmap.to_pil().copy()
    finally:
        if bitmap is not None:
            _close_quietly(bitmap)
        if rotation:
            try:
                page.set_rotation(rotation)
            except Exception:  # pragma: no cover - 恢复失败不应覆盖渲染结果
                pass
    return image, rotation


def _result_from_lines(lines: list[OcrLine], scale: float,
                       rotation: int, error: str = "") -> OcrPageResult:
    mean_score, low_conf_ratio = quality_metrics(lines)
    return OcrPageResult(lines=lines, scale=scale, mean_score=mean_score,
                         low_conf_ratio=low_conf_ratio, rotation=rotation,
                         error=error)


def ocr_pdf_page_result(page, dpi: int = DEFAULT_DPI, *,
                         locale: str | None = None) -> OcrPageResult:
    """渲染单页 PDF（旋转补偿）并 OCR，返回含质量指标的 :class:`OcrPageResult`。"""
    scale = _dpi_scale(dpi)
    with _PDFIUM_LOCK:
        image, rotation = _render_unrotated(page, scale)
    lines = ocr_image(image, locale=locale)
    return _result_from_lines(lines, scale, rotation)


def ocr_pdf_page(page, dpi: int = DEFAULT_DPI, *,
                 locale: str | None = None) -> tuple[list[OcrLine], float]:
    """兼容 v3.1 调用：返回 ``(lines, scale)``。

    与 v3.1 的区别：``/Rotate`` 页按未旋转位图识别，``lines.rect`` 可直接用
    ``x / scale``、``bbox_y1 - y / scale`` 映射回页面坐标。
    """
    result = ocr_pdf_page_result(page, dpi=dpi, locale=locale)
    return result.lines, result.scale


# ────────────────────────────── 批量 / 并行 ──────────────────────────────

def _resolve_workers(workers, page_count: int) -> int:
    """解析 worker 数：显式参数 > ``ZY_V3_OCR_WORKERS`` > 1；夹到 ``[1, MAX_WORKERS]``。"""
    if workers is None:
        raw = os.environ.get("ZY_V3_OCR_WORKERS", "1").strip()
        try:
            workers = int(raw)
        except (TypeError, ValueError):
            workers = 1
    try:
        workers = int(workers)
    except (TypeError, ValueError):
        workers = 1
    if workers < 1:
        workers = 1
    return max(1, min(workers, max(1, int(page_count)), MAX_WORKERS))


def _normalize_pages(pages, total: int) -> list[int]:
    if pages is None:
        return list(range(total))
    normalized: list[int] = []
    seen: set[int] = set()
    for raw in pages:
        try:
            index = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid page index: {raw!r}") from exc
        if index < 0 or index >= total:
            raise ValueError(f"page index out of range: {index} (page_count={total})")
        if index in seen:
            continue
        seen.add(index)
        normalized.append(index)
    return normalized


def _resolve_pdf_document(document):
    """把入参归一化为 ``(pdfium.PdfDocument, owned)``。

    支持：pypdfium2 文档、路径、zy_v3 ``Document``（用其 ``handle`` 或 ``source``）。
    ``owned=True`` 表示本函数打开的，调用方负责关闭。
    """
    import pypdfium2 as pdfium

    if isinstance(document, pdfium.PdfDocument):
        return document, False
    if isinstance(document, (str, os.PathLike)):
        return pdfium.PdfDocument(os.fspath(document)), True
    if isinstance(document, (bytes, bytearray, memoryview)):
        # bytes 是 PDF 数据缓冲区（不是路径），交给 pdfium 直接解析
        return pdfium.PdfDocument(document), True
    handle = getattr(document, "handle", None)
    if isinstance(handle, pdfium.PdfDocument):
        return handle, False
    source = getattr(document, "source", None)
    if source:
        return pdfium.PdfDocument(os.fspath(source)), True
    raise TypeError(
        "ocr_pdf_pages expects a pypdfium2.PdfDocument, a path, "
        f"or a zy_v3 Document, got {type(document).__name__}"
    )


def _ocr_page_serial(pdf, index: int, scale: float,
                     locale: str | None = None) -> OcrPageResult:
    rotation = 0
    try:
        with _PDFIUM_LOCK:
            page = None
            try:
                page = pdf[index]
                image, rotation = _render_unrotated(page, scale)
            finally:
                # PDFium 页面必须在同一把锁内关闭（PDFium 非线程安全）
                _close_quietly(page)
    except OcrUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - 单页渲染失败不拖垮整批（记录 error）
        return _result_from_lines([], scale, rotation,
                                  error=f"{type(exc).__name__}: {exc}")
    try:
        lines = ocr_image(image, locale=locale)
    except OcrUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - 单页推理失败只标记该页
        return _result_from_lines([], scale, rotation,
                                  error=f"{type(exc).__name__}: {exc}")
    return _result_from_lines(lines, scale, rotation)


def _ocr_page_parallel(pdf, index: int, scale: float,
                       pool: _EnginePool) -> OcrPageResult:
    rotation = 0
    try:
        with _PDFIUM_LOCK:
            page = None
            try:
                page = pdf[index]
                image, rotation = _render_unrotated(page, scale)
            finally:
                # PDFium 页面必须在同一把锁内关闭（PDFium 非线程安全）
                _close_quietly(page)
    except OcrUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - 单页渲染失败只标记该页
        return _result_from_lines([], scale, rotation,
                                  error=f"{type(exc).__name__}: {exc}")
    engine = pool.get()  # OcrUnavailable 直接抛出（环境下问题、整批失败）
    array = _as_array(image)
    try:
        raw = engine(array)
    except Exception as exc:  # noqa: BLE001 - 单页推理失败只标记该页
        return _result_from_lines([], scale, rotation,
                                  error=f"{type(exc).__name__}: {exc}")
    return _result_from_lines(_to_lines(raw), scale, rotation)


def ocr_pdf_pages(document, pages=None, workers=None,
                  dpi: int = DEFAULT_DPI, *,
                  locale: str | None = None) -> dict[int, OcrPageResult]:
    """对 PDF 的指定页做 OCR，返回 ``{page_index: OcrPageResult}``。

    Args:
        document: pypdfium2 ``PdfDocument``、文件路径，或 zy_v3 ``Document``。
        pages: 页号列表（``None`` = 全部页）；结果按页号升序返回。
        workers: 并行度；``None`` 时读 ``ZY_V3_OCR_WORKERS``（默认 1）。
            1 = 串行（共享单例引擎）；>1 = 线程池 + 每线程独立引擎，结果与串行一致。
        dpi: 渲染 DPI（默认 200）。

    Raises:
        OcrUnavailable: OCR 被禁用（``ZY_V3_OCR=0``）或引擎不可用。
        ValueError: 页号非法。
        TypeError: ``document`` 类型不支持。
    """
    scale = _dpi_scale(dpi)
    if not enabled():
        raise OcrUnavailable("OCR disabled by ZY_V3_OCR=0")
    pdf, owned = _resolve_pdf_document(document)
    try:
        total = len(pdf)
        indices = _normalize_pages(pages, total)
        if not indices:
            return {}
        from . import tesseract_engine
        worker_count = 1 if tesseract_engine.selected(locale) else _resolve_workers(workers, len(indices))
        results: dict[int, OcrPageResult] = {}
        if worker_count <= 1 or len(indices) == 1:
            for index in indices:
                results[index] = _ocr_page_serial(pdf, index, scale, locale)
            return {index: results[index] for index in sorted(results)}

        pool = _EnginePool(resolve_lang(locale))
        try:
            with ThreadPoolExecutor(max_workers=worker_count,
                                    thread_name_prefix="zy_v3-ocr") as executor:
                futures = [(index, executor.submit(_ocr_page_parallel,
                                                   pdf, index, scale, pool))
                           for index in indices]
                for index, future in futures:
                    results[index] = future.result()
        finally:
            pool.close()
        return {index: results[index] for index in sorted(results)}
    finally:
        if owned:
            _close_quietly(pdf)


__all__ = [
    "DEFAULT_DPI",
    "LOW_CONF_SCORE",
    "LOW_QUALITY_LOW_CONF_RATIO",
    "LOW_QUALITY_MEAN_SCORE",
    "MAX_WORKERS",
    "OcrLine",
    "OcrPageResult",
    "OcrUnavailable",
    "available",
    "enabled",
    "resolve_lang",
    "is_low_quality",
    "ocr_image",
    "ocr_path",
    "ocr_pdf_page",
    "ocr_pdf_page_result",
    "ocr_pdf_pages",
    "quality_metrics",
]
