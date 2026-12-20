"""ORF3 生产口径单测（OCR_REVIEW_FOLLOWUPS_SPEC §3.1 / §4.1）。

纯离线：构造 ``FileOutcome`` / ``FakeOcrBackend``，零网络、零真实模型。
- R-OF3-03：``render_summary`` 降级明细只列 ``status == "success"`` 的条目
  （``aggregate`` 口径不变：仅 success 计降级，对齐 34 号 §3.4）；
- R-OF4-03：``select_degraded_records`` 已登记 ``__all__``；
- R-OF4-01：``--path`` help 与实现同步（``--retry-failed`` /
  ``--retry-degraded`` 时可省略）；
- R-OF1-02：``FakeOcrBackend`` 进度回调异常记 debug 日志（成功与失败
  两条路径各一例，与 ``PaddleOcrHttpBackend._report_progress`` 同文案）。
"""

from __future__ import annotations

import logging

from libs.ocr.base_ocr import OcrUnavailableError
from libs.ocr.fake_backend import FakeOcrBackend
from scripts import ingest as cli
from scripts.ingest import FileOutcome, aggregate, build_parser, render_summary

_FAKE_LOGGER = "libs.ocr.fake_backend"


def _outcome(**overrides) -> FileOutcome:
    defaults = dict(path="docs/a.pdf", status="success", chunks=3, images=0, written=3)
    defaults.update(overrides)
    return FileOutcome(**defaults)


# ---------------------------------------------------------------------------
# R-OF3-03：render_summary 降级明细与 degraded 计数同口径
# ---------------------------------------------------------------------------


def test_render_summary_degraded_detail_excludes_failed_outcome():
    """failed + ocr_fallback=True 的条目不进降级明细（修复前会被错误列出）。"""
    summary = aggregate(
        "default",
        [
            _outcome(path="ok-degraded.pdf", ocr_fallback=True),
            _outcome(
                path="failed-phantom.pdf",
                status="failed",
                error="ValueError: boom",
                ocr_fallback=True,
            ),
        ],
    )
    # aggregate 口径不变：仅 success 计入 degraded（34 号 §3.4）。
    assert summary.degraded == 1
    text = render_summary(summary)
    assert (
        "  degraded: 1 (ocr fallback; start the ocr sidecar, "
        "then run --retry-degraded)" in text
    )
    degraded_block = text.split("degraded:")[1]
    assert "    - ok-degraded.pdf" in degraded_block
    assert "failed-phantom.pdf" not in degraded_block


# ---------------------------------------------------------------------------
# R-OF4-03：__all__ 登记
# ---------------------------------------------------------------------------


def test_select_degraded_records_registered_in_all():
    assert "select_degraded_records" in cli.__all__


# ---------------------------------------------------------------------------
# R-OF4-01：--path help 与实现同步
# ---------------------------------------------------------------------------


def test_build_parser_path_help_covers_retry_degraded():
    parser = build_parser()
    path_action = next(
        a for a in parser._actions if "--path" in a.option_strings
    )
    assert "--retry-failed" in path_action.help
    assert "--retry-degraded" in path_action.help
    assert "--retry-degraded" in parser.format_help()


# ---------------------------------------------------------------------------
# R-OF1-02：FakeOcrBackend 进度回调异常记 debug 日志
# ---------------------------------------------------------------------------


def test_fake_ocr_callback_error_logged_on_success_path(caplog, tmp_path):
    backend = FakeOcrBackend(texts={0: "hello"})
    calls: list[tuple[int, int]] = []

    def bad_cb(done: int, total: int) -> None:
        calls.append((done, total))
        raise RuntimeError("cb exploded")

    with caplog.at_level(logging.DEBUG, logger=_FAKE_LOGGER):
        result = backend.ocr_pdf_pages(
            tmp_path / "sample.pdf", [0, 1], dpi=200, lang="ch", on_progress=bad_cb
        )

    # 回调失败不影响识别结果，事件序列完整（末次 done == total）。
    assert [p.page_index for p in result.pages] == [0, 1]
    assert calls == [(1, 2), (2, 2)]
    records = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG
        and "ocr progress callback failed" in r.getMessage()
    ]
    assert len(records) == 2
    assert "RuntimeError" in records[0].getMessage()
    assert "1/2" in records[0].getMessage()


def test_fake_ocr_callback_error_logged_on_error_path(caplog, tmp_path):
    backend = FakeOcrBackend(
        error=OcrUnavailableError("sidecar down"), error_pages={1}
    )

    def bad_cb(done: int, total: int) -> None:
        raise ValueError("cb boom")

    with caplog.at_level(logging.DEBUG, logger=_FAKE_LOGGER):
        result = backend.ocr_pdf_pages(
            tmp_path / "sample.pdf", [0, 1], dpi=200, lang="ch", on_progress=bad_cb
        )

    # 页 0 成功、页 1 计入失败页；两页的回调异常都记 debug。
    assert [p.page_index for p in result.pages] == [0]
    assert result.failed_pages == [1]
    records = [
        r
        for r in caplog.records
        if "ocr progress callback failed" in r.getMessage()
    ]
    assert len(records) == 2
    assert "2/2" in records[1].getMessage()
