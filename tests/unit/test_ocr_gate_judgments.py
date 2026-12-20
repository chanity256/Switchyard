"""ORF5（OCR_REVIEW_FOLLOWUPS_SPEC §3.2 / §4.1）：OF6 门控①③判定纯函数离线用例。

判定函数定义在 ``tests/e2e/test_ocr_integration.py``（门控用例内联使用），此处
以离线方式锁定五种关键情形：零触发 → skip、触发无事件 → fail、JSON 损坏 →
fail、ocr_pages 非空但 on_ocr_pages 为空 → fail、正常 → pass；另覆盖记录缺失 /
未知版本 / 分批不完整 / 跳过计数不符 / 非 OCR 页图片未描述等收紧分支。
零网络、零真实模型。
"""

from __future__ import annotations

from tests.e2e.test_ocr_integration import (
    VERDICT_FAIL,
    VERDICT_PASS,
    VERDICT_SKIP,
    compute_uncovered_non_ocr,
    decode_image_captions,
    decode_record_images,
    judge_captioner_ocr_skip,
    judge_load_progress,
)

# ---------------------------------------------------------------------------
# 门控① judge_load_progress（R-OF6-02，D2 方案 A）
# ---------------------------------------------------------------------------


def test_progress_zero_trigger_skips_with_sample_reason():
    """零 OCR 触发页（parser_version=PdfLoader）→ skip，写明样本前提原因。"""
    verdict, reason = judge_load_progress("PdfLoader", [])
    assert verdict == VERDICT_SKIP
    assert "样本前提" in reason
    assert "PdfLoader" in reason


def test_progress_triggered_without_batch_events_fails():
    """OCR 已触发但无分批事件 → fail（进度上报回归，不再 skip）。"""
    verdict, reason = judge_load_progress("PdfLoader+ocr", [("load", 1, 1)])
    assert verdict == VERDICT_FAIL
    assert "无分批进度事件" in reason


def test_progress_triggered_fallback_also_fails_without_events():
    verdict, _reason = judge_load_progress("PdfLoader+ocr_fallback", [])
    assert verdict == VERDICT_FAIL


def test_progress_normal_multi_batch_passes():
    events = [
        ("load", 3, 10),
        ("load", 6, 10),
        ("load", 9, 10),
        ("load", 10, 10),
        ("load", 1, 1),
    ]
    verdict, reason = judge_load_progress("PdfLoader+ocr", events)
    assert verdict == VERDICT_PASS
    assert "batch_events" in reason


def test_progress_missing_record_fails():
    verdict, reason = judge_load_progress(None, [("load", 1, 1)])
    assert verdict == VERDICT_FAIL
    assert "历史表无该文件记录" in reason


def test_progress_unknown_parser_version_fails():
    verdict, reason = judge_load_progress("SomeLoader", [("load", 1, 1)])
    assert verdict == VERDICT_FAIL
    assert "未知 parser_version" in reason


def test_progress_last_batch_incomplete_fails():
    events = [("load", 3, 10), ("load", 6, 10), ("load", 1, 1)]
    verdict, reason = judge_load_progress("PdfLoader+ocr", events)
    assert verdict == VERDICT_FAIL
    assert "done != total" in reason


def test_progress_missing_closeout_fails():
    events = [("load", 3, 10), ("load", 6, 10), ("load", 10, 10)]
    verdict, _reason = judge_load_progress("PdfLoader+ocr", events)
    assert verdict == VERDICT_FAIL


def test_progress_single_batch_fails():
    verdict, reason = judge_load_progress(
        "PdfLoader+ocr", [("load", 10, 10), ("load", 1, 1)]
    )
    assert verdict == VERDICT_FAIL
    assert "少于 2 次" in reason


# ---------------------------------------------------------------------------
# 门控③ decode_record_images（R-OF6-01）
# ---------------------------------------------------------------------------


def test_decode_corrupt_json_fails_with_record_id_and_raw_prefix():
    raw = '{"broken": [1, 2'
    images, err = decode_record_images("rec-42", raw)
    assert images is None
    assert "rec-42" in err
    assert raw in err  # 原始值不足 200 字符时应原样出现
    assert "解析失败" in err


def test_decode_json_non_list_fails():
    raw = '{"a": 1}'
    images, err = decode_record_images("rec-7", raw)
    assert images is None
    assert "rec-7" in err
    # R-ORF5-01：解析结果不是列表分支同样带原始值前 200 字符（与 JSON 解码失败分支一致）。
    assert "原始值前 200 字符" in err
    assert repr(raw)[:200] in err


def test_decode_non_string_non_list_fails():
    images, err = decode_record_images("rec-8", 123)
    assert images is None
    assert "rec-8" in err
    # R-ORF5-01：类型异常分支同样带原始值前 200 字符（非字符串也保留现场定位信息）。
    assert "原始值前 200 字符" in err
    assert repr(123)[:200] in err


def test_decode_valid_json_string_returns_images():
    raw = '[{"id": "img1", "page": 0, "path": "/tmp/a.png"}]'
    images, err = decode_record_images("rec-1", raw)
    assert err == ""
    assert images == [{"id": "img1", "page": 0, "path": "/tmp/a.png"}]


def test_decode_none_returns_empty():
    images, err = decode_record_images("rec-2", None)
    assert images == []
    assert err == ""


def test_decode_plain_list_passes_through():
    images, err = decode_record_images("rec-3", [{"id": "img2"}])
    assert images == [{"id": "img2"}]
    assert err == ""


# ---------------------------------------------------------------------------
# 门控③ judge_captioner_ocr_skip（R-OF6-03/05，D2 方案 A）
# ---------------------------------------------------------------------------

_IMG = {"id": "img1", "page": 0, "path": "/tmp/a.png"}


def _pass_args(**overrides):
    args = {
        "parser_version": "PdfLoader+ocr",
        "ocr_pages": [1],
        "images": [dict(_IMG)],
        "on_ocr_pages": [dict(_IMG)],
        "images_skipped_ocr": 1,
        "uncovered_non_ocr": [],
    }
    args.update(overrides)
    return args


def test_captioner_normal_passes():
    verdict, reason = judge_captioner_ocr_skip(**_pass_args())
    assert verdict == VERDICT_PASS
    assert "on_ocr_pages=1" in reason


def test_captioner_zero_trigger_skips():
    verdict, reason = judge_captioner_ocr_skip(
        **_pass_args(
            parser_version="PdfLoader",
            ocr_pages=[],
            images=[dict(_IMG)],
            on_ocr_pages=[],
            images_skipped_ocr=0,
        )
    )
    assert verdict == VERDICT_SKIP
    assert "样本前提" in reason


def test_captioner_triggered_but_ocr_pages_missing_fails():
    """OCR 已触发但 metadata ocr_pages 为空（回填元数据丢失）→ fail。"""
    verdict, reason = judge_captioner_ocr_skip(
        **_pass_args(ocr_pages=[], on_ocr_pages=[], images_skipped_ocr=0)
    )
    assert verdict == VERDICT_FAIL
    assert "ocr_pages 为空" in reason


def test_captioner_ocr_pages_without_on_ocr_images_fails():
    """ocr_pages 非空但无图片位于回填页（on_ocr_pages 为空）→ fail。"""
    verdict, reason = judge_captioner_ocr_skip(
        **_pass_args(on_ocr_pages=[], images_skipped_ocr=0)
    )
    assert verdict == VERDICT_FAIL
    assert "on_ocr_pages 为空" in reason


def test_captioner_skip_count_mismatch_fails():
    verdict, reason = judge_captioner_ocr_skip(**_pass_args(images_skipped_ocr=0))
    assert verdict == VERDICT_FAIL
    assert "images_skipped_ocr=0" in reason


def test_captioner_skip_count_missing_fails():
    verdict, _reason = judge_captioner_ocr_skip(**_pass_args(images_skipped_ocr=None))
    assert verdict == VERDICT_FAIL


def test_captioner_uncovered_non_ocr_image_fails():
    off_page = {"id": "img2", "page": 5, "path": "/tmp/b.png"}
    verdict, reason = judge_captioner_ocr_skip(
        **_pass_args(images=[dict(_IMG), dict(off_page)], uncovered_non_ocr=["img2"])
    )
    assert verdict == VERDICT_FAIL
    assert "img2" in reason


def test_captioner_missing_record_fails():
    verdict, reason = judge_captioner_ocr_skip(**_pass_args(parser_version=None))
    assert verdict == VERDICT_FAIL
    assert "历史表无该文件记录" in reason


def test_captioner_unknown_version_fails():
    verdict, reason = judge_captioner_ocr_skip(**_pass_args(parser_version="WeirdLoader"))
    assert verdict == VERDICT_FAIL
    assert "未知 parser_version" in reason


# ---------------------------------------------------------------------------
# 非 OCR 页图片覆盖判定 compute_uncovered_non_ocr（R-ORF5-02：以 Captioner
# image_captions 产出为准，MRI3 同内容去重命中不误判 fail）
# ---------------------------------------------------------------------------


def test_uncovered_non_ocr_dedup_hit_not_flagged():
    """MRI3 去重命中：非 OCR 页图片有 image_captions 产出（无直接 Vision 调用）→ 不 fail。"""
    off_page = {"id": "img2", "page": 5, "path": "/tmp/b.png"}
    uncovered = compute_uncovered_non_ocr([dict(_IMG), dict(off_page)], [1], {"img2"})
    assert uncovered == []


def test_uncovered_non_ocr_without_caption_still_flagged():
    """收紧意图保留：非 OCR 页图片无任何描述产出 → 仍计入 uncovered（fail）。"""
    off_page = {"id": "img2", "page": 5, "path": "/tmp/b.png"}
    uncovered = compute_uncovered_non_ocr([dict(_IMG), dict(off_page)], [1], set())
    assert uncovered == ["img2"]


def test_uncovered_ocr_page_image_never_flagged():
    """OCR 回填页图片永不进入 uncovered（Captioner 跳过是预期行为）。"""
    uncovered = compute_uncovered_non_ocr([dict(_IMG)], [1], set())
    assert uncovered == []


# ---------------------------------------------------------------------------
# decode_image_captions（R-ORF5-04：image_captions 解析失败 fail-fast，
# 与 decode_record_images 同纪律，不再静默置空）
# ---------------------------------------------------------------------------


def test_image_captions_corrupt_json_reports_error_with_raw_prefix():
    """JSON 损坏 → 错误信息含 record id 与原始值前 200 字符（不静默置空）。"""
    raw = '{"img1": "描述", "broken": '
    caps, err = decode_image_captions("rec-1", raw)
    assert caps == {}
    assert "image_captions metadata JSON 解析失败" in err
    assert "rec-1" in err
    assert repr(raw)[:200] in err


def test_image_captions_non_mapping_reports_error():
    """解析结果不是映射（如 JSON 数组）→ 错误信息含类型与原始值前缀。"""
    caps, err = decode_image_captions("rec-2", '["img1", "img2"]')
    assert caps == {}
    assert "不是映射" in err
    assert "rec-2" in err


def test_image_captions_wrong_type_reports_error():
    """类型异常（int）→ 错误信息含类型名与原始值前缀。"""
    caps, err = decode_image_captions("rec-3", 3)
    assert caps == {}
    assert "类型异常" in err
    assert "int" in err


def test_image_captions_valid_inputs_roundtrip():
    """dict 直传与 JSON 字符串两种形态都归一化为 {image_id: caption}。"""
    caps, err = decode_image_captions("rec-4", {"img1": "描述一"})
    assert err == ""
    assert caps == {"img1": "描述一"}
    caps, err = decode_image_captions("rec-5", '{"img2": "描述二"}')
    assert err == ""
    assert caps == {"img2": "描述二"}
    caps, err = decode_image_captions("rec-6", None)
    assert err == ""
    assert caps == {}
