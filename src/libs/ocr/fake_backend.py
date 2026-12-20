"""确定性 Fake OCR 后端 — PDF_SCAN_OCR_FALLBACK_SPEC §3.2.2（阶段 OCR2）。

按页码字典返回确定性文本或按配置抛出指定 ``OcrError`` 子类，供单元
测试与集成测试离线注入（零网络、零模型）。工厂键 ``fake`` 仅测试使用，
生产 ``enabled=true`` 时应选 ``paddleocr_http``。

行为与 ``PaddleOcrHttpBackend`` 同语义：批级异常（超时 / 响应类）汇总进
``failed_pages`` / ``errors`` 不外抛；``OcrUnavailableError`` 记入
``errors`` 并由 ``ocr_pdf_pages`` 停止剩余批次。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Sequence

from libs.ocr.base_ocr import (
    BaseOcrBackend,
    OcrBatchResult,
    OcrError,
    OcrPageResult,
)
from libs.ocr.ocr_factory import OcrFactory

__all__ = ["FakeOcrBackend"]

#: 进度回调异常隔离日志（与 ``PaddleOcrHttpBackend._report_progress`` 同文案）。
logger = logging.getLogger(__name__)


@OcrFactory.register("fake")
class FakeOcrBackend(BaseOcrBackend):
    """离线确定性 OCR 后端（测试注入用）。"""

    def __init__(
        self,
        config: Any | None = None,
        *,
        texts: dict[int, str] | None = None,
        confidence: float = 0.99,
        error: OcrError | None = None,
        error_pages: Sequence[int] | None = None,
        ready: bool = True,
    ) -> None:
        """Args:
            config: ``IngestionOcrConfig``（工厂统一传入；本后端忽略，
                仅为对齐注册构造函数签名）。
            texts: ``{0-based 页索引: 识别文本}``；缺失页返回空文本。
            confidence: 返回页的固定置信度。
            error: 配置的异常；非 None 时对 ``error_pages`` 内的页（缺省
                为全部请求页）注入该异常，模拟批级失败或全局不可用。
            error_pages: 注入异常的页索引集合；None 表示全部页。
            ready: ``probe_ready()`` 返回值（OF4，测试未就绪分支用）。
        """
        self._texts = dict(texts or {})
        self._confidence = confidence
        self._error = error
        self._error_pages = set(error_pages) if error_pages is not None else None
        self._ready = ready

    @property
    def backend_name(self) -> str:
        return "fake"

    def probe_ready(self) -> bool:
        return self._ready

    def ocr_pdf_pages(
        self,
        pdf_path: Path,
        page_indices: Sequence[int],
        *,
        dpi: int,
        lang: str,
        stop_on_error: bool = False,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> OcrBatchResult:
        result = OcrBatchResult(engine="fake")
        indices = [int(i) for i in page_indices]
        total = len(indices)
        if self._error is None:
            result.pages = [
                OcrPageResult(
                    page_index=i,
                    text=self._texts.get(i, ""),
                    confidence=self._confidence,
                )
                for i in indices
            ]
            if on_progress is not None:
                for done in range(1, total + 1):
                    try:
                        on_progress(done, total)
                    except Exception as exc:  # noqa: BLE001 - 进度回调失败不影响识别结果
                        logger.debug(
                            "ocr progress callback failed at %d/%d: %s: %s",
                            done, total, type(exc).__name__, exc,
                        )
            return result

        error = self._error
        done = 0
        for i in indices:
            if self._error_pages is None or i in self._error_pages:
                result.errors.append(error)
                result.failed_pages.append(i)
            else:
                result.pages.append(
                    OcrPageResult(
                        page_index=i,
                        text=self._texts.get(i, ""),
                        confidence=self._confidence,
                    )
                )
            # 按页回调（成功/失败页都计入），末次 done == total。
            done += 1
            if on_progress is not None:
                try:
                    on_progress(done, total)
                except Exception as exc:  # noqa: BLE001 - 进度回调失败不影响识别结果
                    logger.debug(
                        "ocr progress callback failed at %d/%d: %s: %s",
                        done, total, type(exc).__name__, exc,
                    )
        return result
