"""``scripts/benchmark_rcb.py`` 单元测试（RCB1 语料快照与 HotpotQA 续抽；RCB3 运行器扩展）。

纯离线：tmp_path 内搭建小型三层来源 fixture（SB1 store + manifest、SBF
hotpotqa corpus + manifest、tenk PDFs + LB1 manifest、6 题 HotpotQA 数据集），
覆盖：白名单内逐文件复制与 SHA256 交叉校验、哈希不符 / 缺失 / 白名单外 /
排除清单路径均失败、manifest 含 stratum、新根下无 data/db；HotpotQA 续抽
保留冻结 25 题、显式 13/12（测试用小数量注入）、固定 seed 可复现、原
manifest 标题与文件名逐字不变、slug 冲突追加后缀。零网络、零真实模型、
零外部数据（不读真实缓存）。

RCB3 追加（SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §3.5–§3.7）：运行器
``anchor_hit_norm``（D10 规范化 / 短锚点 / 多跳逐文件）、records 带
``stratum`` / ``answerable``、Grounded Accuracy、按层 / 层 × 桶聚合与题集无
``stratum`` 时输出逐字一致；``summarize``（18 项检验统一 Holm、只取可答题、
manifest / collection 一致性、官方口径 EM/F1）与 ``spot-check``（按层 × 标签、
每层 ≥15%、固定 seed）；judge 合法 null（在 ``test_benchmark_judge_blind.py``）；
摄取 ``--config-source git:HEAD``（注入 fake git 读取函数）。

RCB4 追加（§5 RCB4 / §3.8 D8）：摄取报告按层统计（``strata_stats`` 纯函数：
每层 files / raw_bytes / chunks / embedding token 下界，manifest 无 stratum
返回 None 输出不变）；``run_ingest`` 门控编排（D8 预算门、前置分层计数校验、
生产 data/db 前后指纹、配置提交号与 HEAD 一致；runner / hash / head 全注入
fake，零网络、零真实摄取）。
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO / "scripts"


def _load(name: str):
    path = _SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


rcb = _load("benchmark_rcb")
hq = _load("benchmark_sbf_hotpotqa")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write(path: Path, text: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {
        "bytes": len(text.encode("utf-8")),
        "sha256": _sha(text),
    }


# ---------------------------------------------------------------------------
# HotpotQA 数据集 fixture（官方 distractor 字段形态，6 题：3 bridge / 3 comparison）
# ---------------------------------------------------------------------------


def _record(
    qid: str,
    qtype: str,
    question: str,
    answer: str,
    context: list[tuple[str, list[str]]],
    supporting: list[tuple[str, int]],
) -> dict:
    return {
        "_id": qid,
        "answer": answer,
        "question": question,
        "type": qtype,
        "level": "hard",
        "supporting_facts": {"title": [t for t, _ in supporting], "sent_id": [i for _, i in supporting]},
        "context": {
            "title": [t for t, _ in context],
            "sentences": [list(ss) for _, ss in context],
        },
    }


DATASET = [
    _record(
        "f1", "bridge", "Where was the director of film X born?", "Boston",
        [
            ("Film X", ["Film X is a 1990 drama. ", "It was directed by Ann Lee. "]),
            ("Ann Lee", ["Ann Lee is an American director. ", "She was born in Boston. "]),
        ],
        [("Ann Lee", 1), ("Film X", 1)],
    ),
    _record(
        "f2", "comparison", "Who is older, Ann Lee or Jo Blue?", "Ann Lee",
        [
            ("Ann Lee", ["Ann Lee was born in 1960. "]),
            ("Jo Blue", ["Jo Blue was born in 1975. "]),
        ],
        [("Ann Lee", 0), ("Jo Blue", 0)],
    ),
    _record(
        "f3", "bridge", "What river runs through the city of film Y's premiere?", "Seine",
        [
            ("Film Y", ["Film Y premiered in Paris. ", "It is a comedy. "]),
            ("Paris", ["The Seine flows through Paris. "]),
        ],
        [("Paris", 0)],
    ),
    _record(
        "f4", "comparison", "Which has more seats, hall A or hall B?", "hall A",
        [
            ("Hall A", ["Hall A seats 2,000 people. "]),
            ("Hall B", ["Hall B seats 1,500 people. "]),
        ],
        [("Hall A", 0), ("Hall B", 0)],
    ),
    _record(
        "f5", "bridge", "Who wrote the novel that inspired film Z?", "Emily Bronte",
        [
            ("Film Z", ["Film Z adapts a classic novel. "]),
            ("Wuthering Heights", ["Wuthering Heights was written by Emily Bronte. "]),
        ],
        [("Wuthering Heights", 0)],
    ),
    _record(
        "f6", "comparison", "Which is longer, route one or route two?", "route one",
        [
            ("U.S. Route 1", ["U.S. Route 1 runs along the coast. "]),
            ("Route 2", ["Route 2 is a short road. "]),
        ],
        [("U.S. Route 1", 0)],
    ),
]

FROZEN_IDS = ["f1", "f2", "f3"]  # 1 bridge + 2 comparison（对齐真实冻结 25 题的 12/13 形态）


@pytest.fixture()
def hotpot_env(tmp_path):
    """数据集 + 冻结清单 + 原 244→2 篇语料 manifest。"""
    dataset_file = tmp_path / "external" / "hotpot_dev_distractor_v1.json"
    dataset_file.parent.mkdir(parents=True)
    dataset_file.write_text(json.dumps(DATASET, ensure_ascii=False), encoding="utf-8")

    frozen = {
        "seed": 20261206,
        "n": len(FROZEN_IDS),
        "sampled": len(FROZEN_IDS),
        "dataset": str(dataset_file),
        "dataset_sha256": hashlib.sha256(dataset_file.read_bytes()).hexdigest(),
        "samples": [
            {"id": qid, "type": next(r["type"] for r in DATASET if r["_id"] == qid), "level": "hard"}
            for qid in FROZEN_IDS
        ],
    }
    frozen_file = tmp_path / "sbf" / "sample_ids.json"
    frozen_file.parent.mkdir(parents=True)
    frozen_file.write_text(json.dumps(frozen, ensure_ascii=False, indent=2), encoding="utf-8")

    corpus_dir = tmp_path / "sbf" / "corpus"
    entries = []
    for title, text in [
        ("Film X", "# Film X\n\nFilm X is a 1990 drama. It was directed by Ann Lee.\n"),
        ("Ann Lee", "# Ann Lee\n\nAnn Lee is an American director. She was born in Boston.\n"),
        ("Jo Blue", "# Jo Blue\n\nJo Blue was born in 1975.\n"),
        ("Paris", "# Paris\n\nThe Seine flows through Paris.\n"),
    ]:
        info = _write(corpus_dir / f"{hq.slugify(title)}.md", text)
        entries.append({"path": f"{hq.slugify(title)}.md", "title": title, **info})
    (corpus_dir / "manifest.json").write_text(
        json.dumps({"corpus_dir": str(corpus_dir), "files": entries, "question_count": 3}, ensure_ascii=False),
        encoding="utf-8",
    )
    return {
        "dataset": dataset_file,
        "frozen_ids": frozen_file,
        "original_manifest": corpus_dir / "manifest.json",
        "corpus_dir": corpus_dir,
    }


# ---------------------------------------------------------------------------
# hotpot-extend（D9 续抽）
# ---------------------------------------------------------------------------


class TestExtendHotpotqa:
    def test_explicit_counts_disjoint_and_freeze_fields(self, tmp_path, hotpot_env):
        out_ids = tmp_path / "rcb" / "rcb_hotpotqa_sample_ids.json"
        ext_dir = tmp_path / "rcb" / "hotpotqa-extension"
        freeze = rcb.extend_hotpotqa(
            dataset_path=hotpot_env["dataset"],
            frozen_ids_path=hotpot_env["frozen_ids"],
            out_ids_path=out_ids,
            extension_dir=ext_dir,
            original_manifest_path=hotpot_env["original_manifest"],
            seed=20261207,
            n_bridge=1,
            n_comparison=2,
        )
        frozen_ids = [s["id"] for s in freeze["frozen"]]
        extended_ids = [s["id"] for s in freeze["extended"]]
        assert frozen_ids == FROZEN_IDS  # 冻结 25 题（此处 3 题）原样保留、顺序不变
        assert not (set(frozen_ids) & set(extended_ids))  # 与原集合不相交
        types = [s["type"] for s in freeze["extended"]]
        assert types.count("bridge") == 1 and types.count("comparison") == 2  # 显式数量
        # 合计各半：frozen 2 bridge + 1 comparison，extended 1 + 2 → 3 / 3
        all_types = [s["type"] for s in freeze["frozen"]] + types
        assert all_types.count("bridge") == all_types.count("comparison")
        assert freeze["seed_frozen"] == 20261206 and freeze["seed_extend"] == 20261207
        assert freeze["dataset_sha256"] == hashlib.sha256(
            hotpot_env["dataset"].read_bytes()
        ).hexdigest()

    def test_fixed_seed_reproducible(self, tmp_path, hotpot_env):
        runs = []
        for i in (1, 2):
            out_ids = tmp_path / f"out{i}.json"
            freeze = rcb.extend_hotpotqa(
                dataset_path=hotpot_env["dataset"],
                frozen_ids_path=hotpot_env["frozen_ids"],
                out_ids_path=out_ids,
                extension_dir=tmp_path / f"ext{i}",
                original_manifest_path=hotpot_env["original_manifest"],
                seed=20261207,
                n_bridge=1,
                n_comparison=2,
            )
            runs.append([s["id"] for s in freeze["extended"]])
        assert runs[0] == runs[1]

    def test_original_corpus_untouched_new_titles_appended(self, tmp_path, hotpot_env):
        before = json.loads(hotpot_env["original_manifest"].read_text(encoding="utf-8"))
        out_ids = tmp_path / "out.json"
        ext_dir = tmp_path / "ext"
        rcb.extend_hotpotqa(
            dataset_path=hotpot_env["dataset"],
            frozen_ids_path=hotpot_env["frozen_ids"],
            out_ids_path=out_ids,
            extension_dir=ext_dir,
            original_manifest_path=hotpot_env["original_manifest"],
            seed=20261207,
            n_bridge=1,
            n_comparison=2,
        )
        after = json.loads(hotpot_env["original_manifest"].read_text(encoding="utf-8"))
        assert before == after  # 原 manifest 逐字不变
        for entry in before["files"]:  # 原文件未被改写
            assert (hotpot_env["corpus_dir"] / entry["path"]).read_text(
                encoding="utf-8"
            ) and (hotpot_env["corpus_dir"] / entry["path"]).read_bytes()[
                : len(b"#")
            ] == b"#"
        ext_manifest = json.loads((ext_dir / "manifest.json").read_text(encoding="utf-8"))
        titles = {e["title"] for e in ext_manifest["files"]}
        # f4 / f5 / f6 的非重复新标题都进了扩展目录；"Film X" / "Ann Lee" 复用原文件
        assert "Hall A" in titles and "Wuthering Heights" in titles
        assert "Film X" not in titles

    def test_slug_collision_appends_suffix(self, tmp_path, hotpot_env):
        # "U.S. Route 1" 的 slug 是 u_s_route_1，与原 slug 无冲突；
        # 这里注入一个与原 "Film X"（film_x）slug 冲突的新标题。
        dataset = [dict(r) for r in DATASET]
        dataset.append(
            _record(
                "f7", "bridge", "What studio made film X's sequel?", "Studio A",
                [("Film  X!", ["Film  X! is a sequel. "]), ("Studio A", ["Studio A made it. "])],
                [("Studio A", 0)],
            )
        )
        dataset_file = tmp_path / "dataset2.json"
        dataset_file.write_text(json.dumps(dataset, ensure_ascii=False), encoding="utf-8")
        frozen = json.loads(hotpot_env["frozen_ids"].read_text(encoding="utf-8"))
        frozen["dataset_sha256"] = hashlib.sha256(dataset_file.read_bytes()).hexdigest()
        frozen_file = tmp_path / "frozen2.json"
        frozen_file.write_text(json.dumps(frozen, ensure_ascii=False), encoding="utf-8")

        ext_dir = tmp_path / "ext2"
        rcb.extend_hotpotqa(
            dataset_path=dataset_file,
            frozen_ids_path=frozen_file,
            out_ids_path=tmp_path / "out2.json",
            extension_dir=ext_dir,
            original_manifest_path=hotpot_env["original_manifest"],
            seed=20261207,
            n_bridge=2,
            n_comparison=2,
        )
        files = {e["path"] for e in json.loads((ext_dir / "manifest.json").read_text(encoding="utf-8"))["files"]}
        assert "film_x_2.md" in files  # slug 冲突按追加序取 _2，原 film_x.md 不受影响
        assert (hotpot_env["corpus_dir"] / "film_x.md").exists()

    def test_dataset_sha_mismatch_fails(self, tmp_path, hotpot_env):
        other = tmp_path / "other.json"
        other.write_text(json.dumps(DATASET[:3], ensure_ascii=False), encoding="utf-8")
        with pytest.raises(rcb.CorpusBuildError, match="dataset sha256 mismatch"):
            rcb.extend_hotpotqa(
                dataset_path=other,
                frozen_ids_path=hotpot_env["frozen_ids"],
                out_ids_path=tmp_path / "out.json",
                extension_dir=tmp_path / "ext",
                original_manifest_path=hotpot_env["original_manifest"],
            )

    def test_pool_too_small_fails(self, tmp_path, hotpot_env):
        with pytest.raises(rcb.CorpusBuildError, match="remaining pool too small"):
            rcb.extend_hotpotqa(
                dataset_path=hotpot_env["dataset"],
                frozen_ids_path=hotpot_env["frozen_ids"],
                out_ids_path=tmp_path / "out.json",
                extension_dir=tmp_path / "ext",
                original_manifest_path=hotpot_env["original_manifest"],
                n_bridge=99,
                n_comparison=1,
            )


# ---------------------------------------------------------------------------
# build-corpus（三层白名单快照）
# ---------------------------------------------------------------------------


def _make_sources(tmp_path: Path) -> dict[str, Path]:
    """小型三层来源：repo 3 份（store 里另有 samples/ 与 d1_delta/ 诱饵文件）、
    hotpotqa 原 2 篇 + 扩展 1 篇、tenk 2 份入选 + 1 份未入选。"""
    sb1_store = tmp_path / "sb1-store"
    repo_files = {
        "repo/AGENTS.md": "# AGENTS\n\nbody agents\n",
        "repo/README.md": "# README\n\nbody readme\n",
        "repo/docs/frozen/01_spec.md": "# SPEC\n\nbody spec\n",
    }
    entries = []
    for rel, text in repo_files.items():
        info = _write(sb1_store / rel, text)
        entries.append({"path": rel, "format": "md", "lang": "zh-en-mixed", **info})
    decoy_samples = sb1_store / "samples" / "built.md"
    decoy_samples.parent.mkdir(parents=True, exist_ok=True)
    decoy_samples.write_text("decoy\n", encoding="utf-8")
    decoy_delta = sb1_store / "d1_delta" / "delta.md"
    decoy_delta.parent.mkdir(parents=True, exist_ok=True)
    decoy_delta.write_text("decoy\n", encoding="utf-8")
    # manifest 里登记一个 samples/ 条目（对齐真实 SB1 manifest 46 条形态），
    # 确保只有 repo/ 子集被采纳。
    entries.append(
        {"path": "samples/built.md", "format": "md", "lang": "en",
         **{"bytes": 6, "sha256": _sha("decoy\n")}}
    )
    sb1_manifest = tmp_path / "sb1-manifest.json"
    sb1_manifest.write_text(
        json.dumps(
            {"snapshot_id": "sb1-test", "repo_head": "9c87564", "files": entries},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    sbf_corpus = tmp_path / "sbf-corpus"
    sbf_entries = []
    for rel, text in [
        ("film_x.md", "# Film X\n\nFilm X is a 1990 drama. It was directed by Ann Lee.\n"),
        ("paris.md", "# Paris\n\nThe Seine flows through Paris.\n"),
    ]:
        info = _write(sbf_corpus / rel, text)
        sbf_entries.append({"path": rel, "title": rel[:-3], **info})
    (sbf_corpus / "manifest.json").write_text(
        json.dumps({"files": sbf_entries, "question_count": 2}, ensure_ascii=False), encoding="utf-8"
    )

    extension_dir = tmp_path / "extension"
    info = _write(extension_dir / "hall_a.md", "# Hall A\n\nHall A seats 2,000 people.\n")
    (extension_dir / "manifest.json").write_text(
        json.dumps(
            {"files": [{"path": "hall_a.md", "title": "Hall A", **info}], "question_count": 1},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    tenk_pdfs = tmp_path / "pdfs"
    pdf_entries = []
    for name, text in [
        ("AAPL_2024_10K.pdf", "%PDF apple\n"),
        ("NVDA_2024_10K.pdf", "%PDF nvidia\n"),
        ("XOM_2024_10K.pdf", "%PDF exxon\n"),  # 未入选，必须不进快照
    ]:
        info2 = _write(tenk_pdfs / name, text)
        pdf_entries.append({"file": name, **info2})
    lb1_manifest = tmp_path / "lb1.json"
    lb1_manifest.write_text(json.dumps(pdf_entries, ensure_ascii=False), encoding="utf-8")

    return {
        "sb1_store": sb1_store,
        "sb1_manifest": sb1_manifest,
        "sbf_corpus": sbf_corpus,
        "extension_dir": extension_dir,
        "tenk_pdfs": tenk_pdfs,
        "lb1_manifest": lb1_manifest,
    }


@pytest.fixture()
def sources(tmp_path):
    return _make_sources(tmp_path)


def _build(out_dir: Path, s: dict, **kw) -> dict:
    params = dict(
        sb1_store=s["sb1_store"],
        sb1_manifest=s["sb1_manifest"],
        sbf_corpus=s["sbf_corpus"],
        extension_dir=s["extension_dir"],
        tenk_pdfs=s["tenk_pdfs"],
        lb1_manifest=s["lb1_manifest"],
        tenk_files=("AAPL_2024_10K.pdf", "NVDA_2024_10K.pdf"),
        expected_counts={"repo": 3, "hotpotqa": 3, "tenk": 2},
    )
    params.update(kw)
    return rcb.build_corpus(out_dir, **params)


class TestBuildCorpus:
    def test_copies_whitelist_with_stratum_and_hashes(self, tmp_path, sources):
        out = tmp_path / "snapshot"
        manifest = _build(out, sources)
        assert manifest["total_files"] == 8
        dist = manifest["distribution"]
        assert dist["repo"]["files"] == 3 and dist["hotpotqa"]["files"] == 3 and dist["tenk"]["files"] == 2
        paths = {f["path"] for f in manifest["files"]}
        assert "repo/AGENTS.md" in paths and "hotpotqa/film_x.md" in paths
        assert "hotpotqa/hall_a.md" in paths and "tenk/AAPL_2024_10K.pdf" in paths
        # 白名单外（store 里的诱饵与未入选 PDF）一律不进快照
        assert not any("samples" in p for p in paths)
        assert not any("d1_delta" in p for p in paths)
        assert "tenk/XOM_2024_10K.pdf" not in paths
        assert not (out / "samples").exists() and not (out / "d1_delta").exists()
        assert not (out / "tenk" / "XOM_2024_10K.pdf").exists()
        # manifest 逐文件 SHA256 与实际落盘内容一致、stratum 齐全
        for f in manifest["files"]:
            data = (out / f["path"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == f["sha256"]
            assert f["stratum"] in ("repo", "hotpotqa", "tenk")
            assert f["bytes"] == len(data)
        assert not (out / "data" / "db").exists()

    def test_hash_mismatch_fails(self, tmp_path, sources):
        (sources["sb1_store"] / "repo" / "README.md").write_text("tampered\n", encoding="utf-8")
        with pytest.raises(rcb.CorpusBuildError, match="sha256 mismatch"):
            _build(tmp_path / "snap", sources)

    def test_missing_file_fails(self, tmp_path, sources):
        (sources["tenk_pdfs"] / "NVDA_2024_10K.pdf").unlink()
        with pytest.raises(rcb.CorpusBuildError, match="missing source file"):
            _build(tmp_path / "snap", sources)

    def test_tenk_file_outside_manifest_rejected(self, tmp_path, sources):
        # 请求了 LB1 manifest 中不存在的 10-K → 构建失败
        with pytest.raises(rcb.CorpusBuildError, match="missing from LB1 manifest"):
            _build(tmp_path / "snap", sources, tenk_files=("AAPL_2024_10K.pdf", "BRK_2024_10K.pdf"))
        # 白名单外（manifest 有、TENK_FILES 未选）不得进快照：显式选 XOM 才会带上，
        # 默认白名单（真实 CLI 唯一入口）永远排除它
        manifest = _build(tmp_path / "snap", sources, tenk_files=("XOM_2024_10K.pdf", "NVDA_2024_10K.pdf"))
        assert "tenk/XOM_2024_10K.pdf" in {f["path"] for f in manifest["files"]}
        default = _build(tmp_path / "snap-default", sources)
        assert "tenk/XOM_2024_10K.pdf" not in {f["path"] for f in default["files"]}

    def test_excluded_path_fragments_rejected(self, tmp_path):
        for rel in (
            "repo/samples/leak.md",
            "repo/d1_delta/leak.md",
            "repo/.envrc",
            "repo/data/db/leak.md",
        ):
            with pytest.raises(rcb.CorpusBuildError):
                rcb.check_excluded(rel)
        # 段级匹配不做子串误伤：foo_samples/ 与 samplesheet 不算排除路径
        rcb.check_excluded("hotpotqa/foo_samples/title.md")
        rcb.check_excluded("hotpotqa/samplesheet.md")

    def test_traversal_rejected(self):
        for rel in ("../outside.md", "/abs/path.md", "repo/../../escape.md"):
            with pytest.raises(rcb.CorpusBuildError):
                rcb.check_relative(rel)

    def test_refuses_root_with_data_db(self, tmp_path, sources):
        out = tmp_path / "snap"
        (out / "data" / "db").mkdir(parents=True)
        with pytest.raises(rcb.CorpusBuildError, match="data/db"):
            _build(out, sources)

    def test_count_mismatch_fails(self, tmp_path, sources):
        with pytest.raises(rcb.CorpusBuildError, match="expected 4 files, built 3"):
            _build(tmp_path / "snap", sources, expected_counts={"repo": 4, "hotpotqa": 3, "tenk": 2})


# ---------------------------------------------------------------------------
# 锚点核验（D10 规范化 + 双抽取器 + layout_artifact）
# ---------------------------------------------------------------------------


class TestAnchorVerifier:
    def test_md_hit_and_normalization(self, tmp_path):
        f = tmp_path / "doc.md"
        f.write_text("The quick brown fox, jumps over\nthe lazy dog in 2024!\n", encoding="utf-8")
        verifier = rcb.AnchorVerifier()
        # 标点、大小写、跨行断词差异不影响命中
        res = verifier.check("THE QUICK BROWN FOX, jumps over the lazy DOG in 2024.", f, "md")
        assert res["hit"] and not res["layout_artifact"] and not res["short"]

    def test_short_anchor_not_scored(self, tmp_path):
        f = tmp_path / "doc.md"
        f.write_text("short text here\n", encoding="utf-8")
        called = []

        def spy(path):
            called.append(path)
            return ""

        verifier = rcb.AnchorVerifier(extractors={"md": {"md": spy}})
        res = verifier.check("abc123", f, "md")  # 规范化后 6 字符 < 20
        assert res["short"] is True and res["hit"] is None
        assert not called  # 短锚点不触发抽取

    def test_pdf_dual_extractor_and_layout_artifact(self, tmp_path):
        f = tmp_path / "doc.pdf"
        f.write_bytes(b"%PDF\n")
        norm_a = rcb.normalize_anchor("Alpha anchor text with plenty of characters here")
        norm_b = rcb.normalize_anchor("Beta anchor text with plenty of characters here too")
        norm_c = rcb.normalize_anchor("Gamma anchor text that no extractor will ever find")
        extractors = {
            "pdf": {
                "pypdf": lambda p: f"xx {norm_a} yy {norm_b} zz",
                "markitdown": lambda p: f"mm {norm_a} nn",
            }
        }
        verifier = rcb.AnchorVerifier(extractors=extractors)
        assert verifier.check("Alpha anchor text with plenty of characters here", f, "pdf")[
            "layout_artifact"
        ] is False
        res_b = verifier.check("Beta anchor text with plenty of characters here too", f, "pdf")
        assert res_b["hit"] == "pypdf" and res_b["layout_artifact"] is True  # 只在 pypdf 命中
        res_c = verifier.check("Gamma anchor text that no extractor will ever find", f, "pdf")
        assert res_c["hit"] is None

    def test_check_question_any_source_hit(self, tmp_path):
        a = tmp_path / "a.md"
        a.write_text("first source document body text\n", encoding="utf-8")
        b = tmp_path / "b.md"
        b.write_text("second source document body text\n", encoding="utf-8")
        verifier = rcb.AnchorVerifier()
        q = {
            "expected_sources": ["a.md", "b.md"],
            "evidence_anchors": ["first source document body text"],
            "source_format": "md",
        }
        results = verifier.check_question(q, tmp_path)
        assert results[0]["hit"] is not None


# ---------------------------------------------------------------------------
# 官方题转换（tenk-official / hotpot-questions）
# ---------------------------------------------------------------------------


class TestTenkOfficial:
    def test_selects_single_file_chosen_questions_only(self, tmp_path):
        snap = tmp_path / "snap"
        (snap / "tenk").mkdir(parents=True)
        (snap / "tenk" / "AAPL_2024_10K.pdf").write_bytes(b"%PDF\n")
        questions_json = tmp_path / "questions.json"
        questions_json.write_text(
            json.dumps(
                [
                    {
                        "id": "fh-13",
                        "files": ["AAPL_2024_10K.pdf"],
                        "question": "What amounts does the filing give?",
                        "answer": "2.2 billion dollars",
                        "evidence": [{"quote": "Provisions for inventory and excess purchase obligations totaled 2.2 billion"}],
                        "key_points": ["$2.2 billion"],
                    },
                    {"id": "fh-99", "files": ["XOM_2024_10K.pdf"], "question": "x", "answer": "y", "evidence": []},
                    {"id": "fh-88", "files": ["AAPL_2024_10K.pdf", "NVDA_2024_10K.pdf"], "question": "z", "answer": "w", "evidence": []},
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        out = rcb.tenk_official(questions_json, snap, tenk_files=("AAPL_2024_10K.pdf", "NVDA_2024_10K.pdf"))
        assert len(out) == 1
        q = out[0]
        assert q["id"] == "rcb-tenk-fh-13"
        assert q["expected_sources"] == ["tenk/AAPL_2024_10K.pdf"]  # 路径加 tenk/ 前缀
        assert q["stratum"] == "tenk" and q["origin"] == "official" and q["source_format"] == "pdf"
        assert q["bucket"] == rcb.OFFICIAL_BUCKET["fh-13"]
        assert q["evidence_anchors"] == [
            "Provisions for inventory and excess purchase obligations totaled 2.2 billion"
        ]
        assert q["key_points"] == ["$2.2 billion"] and q["answerable"] is True

    def test_missing_source_in_snapshot_fails(self, tmp_path):
        snap = tmp_path / "snap"
        snap.mkdir()
        questions_json = tmp_path / "questions.json"
        questions_json.write_text(
            json.dumps(
                [{"id": "fh-13", "files": ["AAPL_2024_10K.pdf"], "question": "x", "answer": "y", "evidence": []}]
            ),
            encoding="utf-8",
        )
        with pytest.raises(rcb.CorpusBuildError, match="missing from snapshot"):
            rcb.tenk_official(questions_json, snap, tenk_files=("AAPL_2024_10K.pdf",))


class TestHotpotQuestions:
    def test_converts_with_prefix_and_anchors(self, tmp_path, hotpot_env):
        # 先续抽生成冻结清单与扩展语料
        ext_dir = tmp_path / "ext"
        rcb.extend_hotpotqa(
            dataset_path=hotpot_env["dataset"],
            frozen_ids_path=hotpot_env["frozen_ids"],
            out_ids_path=tmp_path / "out.json",
            extension_dir=ext_dir,
            original_manifest_path=hotpot_env["original_manifest"],
            seed=20261207,
            n_bridge=1,
            n_comparison=2,
        )
        questions = rcb.hotpot_questions(
            hotpot_env["dataset"],
            tmp_path / "out.json",
            hotpot_env["original_manifest"],
            ext_dir / "manifest.json",
        )
        assert len(questions) == 6
        by_id = {q["id"]: q for q in questions}
        q = by_id["rcb-hotpotqa-f1"]
        assert q["stratum"] == "hotpotqa" and q["origin"] == "official" and q["bucket"] == "bridge"
        assert q["expected_sources"] == ["hotpotqa/ann_lee.md", "hotpotqa/film_x.md"]
        assert q["evidence_anchors"] == ["She was born in Boston.", "It was directed by Ann Lee."]
        assert q["reference_answer"] == "Boston"
        # 续抽题的 supporting 标题映射到扩展文件名
        q6 = by_id["rcb-hotpotqa-f6"]
        assert q6["expected_sources"] == ["hotpotqa/u_s_route_1.md"]

    def test_missing_pooled_title_fails(self, tmp_path, hotpot_env):
        rcb.extend_hotpotqa(
            dataset_path=hotpot_env["dataset"],
            frozen_ids_path=hotpot_env["frozen_ids"],
            out_ids_path=tmp_path / "out.json",
            extension_dir=tmp_path / "ext",
            original_manifest_path=hotpot_env["original_manifest"],
            seed=20261207,
            n_bridge=1,
            n_comparison=2,
        )
        # 传入空的原 manifest → 标题未登记
        empty = tmp_path / "empty_manifest.json"
        empty.write_text(json.dumps({"files": []}, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(rcb.CorpusBuildError, match="not pooled"):
            rcb.hotpot_questions(
                hotpot_env["dataset"], tmp_path / "out.json", empty, tmp_path / "ext" / "manifest.json"
            )


# ---------------------------------------------------------------------------
# 题集校验器（validate）
# ---------------------------------------------------------------------------


def _q(qid, *, stratum="repo", bucket="exact_identifier", origin="authored", sources=None, anchors=None):
    return {
        "id": qid,
        "bucket": bucket,
        "lang": "en",
        "question": f"Question {qid} about the corpus with unique wording {qid}?",
        "expected_sources": sources or ["repo/doc.md"],
        "evidence_anchors": anchors or ["anchor text that surely exists in the document"],
        "reference_answer": "42",
        "answerable": True,
        "source_format": "md",
        "stratum": stratum,
        "origin": origin,
    }


@pytest.fixture()
def mini_snapshot(tmp_path):
    snap = tmp_path / "snap"
    (snap / "repo").mkdir(parents=True)
    (snap / "repo" / "doc.md").write_text(
        "anchor text that surely exists in the document\nmore body\n", encoding="utf-8"
    )
    manifest = {
        "files": [{"path": "repo/doc.md", "stratum": "repo", "sha256": "x", "bytes": 1}]
    }
    (snap / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return snap


class TestValidateQuestionSet:
    def _verifier(self):
        return rcb.AnchorVerifier()  # md 抽取读真实 tmp 文件

    def test_valid_set_passes(self, tmp_path, mini_snapshot):
        questions = [_q("q1"), _q("q2")]
        errors = rcb.validate_question_set(
            questions,
            snapshot_root=mini_snapshot,
            snapshot_manifest=mini_snapshot / "manifest.json",
            expected_stratum_counts={"repo": 2},
            expected_bucket_counts={"repo": {"exact_identifier": 2}},
            verifier=self._verifier(),
        )
        assert errors == []

    def test_schema_and_stratum_errors(self, mini_snapshot):
        bad = _q("q1")
        del bad["stratum"]
        errors = rcb.validate_question_set(
            [bad],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert any("missing required field 'stratum'" in e for e in errors)
        illegal = _q("q2", stratum="samples")
        errors = rcb.validate_question_set(
            [illegal],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 0},
            verifier=self._verifier(),
        )
        assert any("illegal stratum" in e for e in errors)

    def test_source_must_be_same_stratum(self, tmp_path, mini_snapshot):
        q = _q("q1", sources=["tenk/AAPL.pdf"])
        errors = rcb.validate_question_set(
            [q],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert any("not in stratum dir repo/" in e for e in errors)
        # 快照 manifest 中 stratum 不符也要报错
        q2 = _q("q2", sources=["repo/other.md"])
        errors = rcb.validate_question_set(
            [q2],
            snapshot_root=mini_snapshot,
            snapshot_manifest=mini_snapshot / "manifest.json",
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert any("missing or wrong stratum" in e for e in errors)

    def test_count_and_bucket_mismatches(self, mini_snapshot):
        errors = rcb.validate_question_set(
            [_q("q1")],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 2},
            expected_bucket_counts={"repo": {"exact_identifier": 5}},
            verifier=self._verifier(),
        )
        assert any("expected 2 questions, got 1" in e for e in errors)
        assert any("bucket exact_identifier: expected 5, got 1" in e for e in errors)

    def test_zero_overlap_official_exempt(self, mini_snapshot):
        base = [{"question": "Question q1 about the corpus with unique wording q1?"}]
        # official 豁免
        errors = rcb.validate_question_set(
            [_q("q1", origin="official")],
            snapshot_root=mini_snapshot,
            overlap_bases=base,
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert errors == []
        # authored 重叠报错
        errors = rcb.validate_question_set(
            [_q("q1")],
            snapshot_root=mini_snapshot,
            overlap_bases=base,
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert any("overlaps an existing question set" in e for e in errors)

    def test_anchor_not_verifiable_fails(self, mini_snapshot):
        q = _q("q1", anchors=["this anchor text does not appear anywhere at all"])
        errors = rcb.validate_question_set(
            [q],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 1},
            verifier=self._verifier(),
        )
        assert any("anchor not verifiable" in e for e in errors)

    def test_question_file_inside_snapshot_root_rejected(self, tmp_path, mini_snapshot):
        inside = mini_snapshot / "questions.jsonl"
        errors = rcb.validate_question_set(
            [_q("q1")],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 1},
            snapshot_root_path=inside,
            verifier=self._verifier(),
        )
        assert any("must not live inside the snapshot root" in e for e in errors)

    def test_duplicate_ids_rejected(self, mini_snapshot):
        errors = rcb.validate_question_set(
            [_q("q1"), _q("q1")],
            snapshot_root=mini_snapshot,
            expected_stratum_counts={"repo": 2},
            verifier=self._verifier(),
        )
        assert any("duplicate question id" in e for e in errors)


# ---------------------------------------------------------------------------
# CLI（离线端到端）
# ---------------------------------------------------------------------------


class TestCli:
    def test_hotpot_extend_end_to_end(self, tmp_path, hotpot_env):
        out_ids = tmp_path / "rcb" / "rcb_hotpotqa_sample_ids.json"
        code = rcb.main(
            [
                "hotpot-extend",
                "--dataset", str(hotpot_env["dataset"]),
                "--frozen-ids", str(hotpot_env["frozen_ids"]),
                "--original-manifest", str(hotpot_env["original_manifest"]),
                "--out-ids", str(out_ids),
                "--extension-dir", str(tmp_path / "rcb" / "hotpotqa-extension"),
                "--seed", "20261207",
                "--n-bridge", "1",
                "--n-comparison", "2",
            ]
        )
        assert code == 0
        freeze = json.loads(out_ids.read_text(encoding="utf-8"))
        assert len(freeze["frozen"]) == 3 and len(freeze["extended"]) == 3

    def test_build_corpus_error_returns_1(self, tmp_path, sources):
        (sources["sb1_store"] / "repo" / "AGENTS.md").write_text("tampered\n", encoding="utf-8")
        code = rcb.main(
            [
                "build-corpus",
                "--out-dir", str(tmp_path / "snap"),
                "--sb1-store", str(sources["sb1_store"]),
                "--sb1-manifest", str(sources["sb1_manifest"]),
                "--sbf-corpus", str(sources["sbf_corpus"]),
                "--extension-dir", str(sources["extension_dir"]),
            ]
        )
        assert code == 1


# ---------------------------------------------------------------------------
# RCB3：运行器扩展（stratum / answerable / anchor_hit_norm / grounded / 按层聚合）
# ---------------------------------------------------------------------------


runner = importlib.import_module("benchmark_sirchmunk_vs_hybrid")


class _HybridRetriever:
    """零网络 fake：按给定 RetrievalResult 列表返回（SB 测试同款）。"""

    def __init__(self, results):
        self.results = results

    def retrieve(self, query, *, collection=None, **kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(results=list(self.results))


def _rcb_question(
    qid: str = "rq1",
    *,
    stratum: str | None = "repo",
    bucket: str = "exact_identifier",
    sources: tuple = ("a.md",),
    anchors: tuple = ("bge reranker model v2 m3",),
    answerable: bool = True,
    question_text: str = "真实语料基准里默认精排模型是什么？",
) -> dict:
    question = {
        "id": qid,
        "bucket": bucket,
        "lang": "zh",
        "question": question_text,
        "expected_sources": list(sources),
        "evidence_anchors": list(anchors),
        "reference_answer": "bge-reranker-v2-m3",
        "answerable": answerable,
        "source_format": "md",
    }
    if stratum is not None:
        question["stratum"] = stratum
    return question


def _hybrid_components(results):
    from core.chat.answer_generator import AnswerGenerator

    return {
        "retriever": _HybridRetriever(results),
        "generator": AnswerGenerator(_DryGenLLM(), prompt_template="Answer:\n{context}"),
    }


class _DryGenLLM:
    def chat_stream(self, messages, *, trace=None, **kwargs):
        yield "dry answer [1]"


def _res(rid: str, source: str, text: str, score: float = 1.0):
    from core.types import RetrievalResult

    return RetrievalResult(chunk_id=rid, score=score, text=text, metadata={"source_path": source})


class TestAnchorHitNorm:
    def test_normalization_cross_line_and_punctuation(self):
        # §1.3 #9：跨行丢空格 + 括号数字，字母数字规范化后仍命中
        pairs = [("repo/a.md", "Common\nstock repurchased 95846 shares of common stock outstanding")]
        assert (
            runner.anchor_hit_norm(pairs, {"repo/a.md"}, ["Common stock repurchased (95,846) shares"])
            == 1.0
        )

    def test_short_and_empty_anchors_not_scored(self):
        pairs = [("a.md", "some longer text here")]
        assert runner.anchor_hit_norm(pairs, {"a.md"}, ["tiny"]) is None  # < 20 字母数字
        assert runner.anchor_hit_norm(pairs, {"a.md"}, []) is None
        assert runner.anchor_hit_norm(pairs, {"a.md"}, ["   "]) is None

    def test_no_gold_sources_none(self):
        assert runner.anchor_hit_norm([("a.md", "text")], set(), ["anchor long enough here"]) is None

    def test_single_source_hit_and_miss(self):
        pairs = [("a.md", "the model is bge reranker model v2 m3 default"), ("b.md", "distractor")]
        assert runner.anchor_hit_norm(pairs, {"a.md"}, ["bge reranker model v2 m3"]) == 1.0
        assert runner.anchor_hit_norm(pairs, {"a.md"}, ["completely different anchor text"]) == 0.0
        # 金标文件没有证据文本（如 DEEP 对 PDF snippet 恒空）→ 未命中
        assert runner.anchor_hit_norm([("b.md", "distractor")], {"a.md"}, ["bge reranker model v2 m3"]) == 0.0

    def test_multihop_requires_each_source(self):
        anchors = ["alpha anchor appears here", "beta anchor appears here"]
        pairs = [("a.md", "alpha anchor appears here"), ("b.md", "nothing relevant")]
        assert runner.anchor_hit_norm(pairs, {"a.md", "b.md"}, anchors, multihop=True) == 0.0
        pairs_full = pairs + [("b.md", "and beta anchor appears here too")]
        assert runner.anchor_hit_norm(pairs_full, {"a.md", "b.md"}, anchors, multihop=True) == 1.0

    def test_multihop_flag_false_takes_any_hit(self):
        pairs = [("a.md", "alpha anchor appears here"), ("b.md", "nothing relevant")]
        assert (
            runner.anchor_hit_norm(pairs, {"a.md", "b.md"}, ["alpha anchor appears here"], multihop=False)
            == 1.0
        )


class TestRunQuestionStratum:
    def test_records_stratum_answerable_and_round_metrics(self):
        results = [_res("c1", "a.md", "default model is bge reranker model v2 m3 ok")]
        record = runner.run_question(
            runner.GROUP_HYBRID_PROD, _rcb_question(), _hybrid_components(results), collection="c"
        )
        assert record["stratum"] == "repo"
        assert record["answerable"] is True
        rr = record["rounds"][0]
        assert rr["anchor_hit_norm"] == 1.0
        assert rr["grounded"] is None  # judge 未运行 → None（聚合跳过）
        # evidence_pairs 保留在 outcome 供逐文件归组
        assert rr["outcome"]["evidence_pairs"] == [("a.md", "default model is bge reranker model v2 m3 ok")]

    def test_grounded_follows_judge(self):
        results = [_res("c1", "a.md", "default model is bge reranker model v2 m3 ok")]
        record = runner.run_question(
            runner.GROUP_HYBRID_PROD,
            _rcb_question(),
            _hybrid_components(results),
            collection="c",
            runs=1,
            judge_fn=lambda q, a, r: True,
        )
        assert record["rounds"][0]["grounded"] is True
        record2 = runner.run_question(
            runner.GROUP_HYBRID_PROD,
            _rcb_question(),
            _hybrid_components(results),
            collection="c",
            runs=1,
            judge_fn=lambda q, a, r: False,
        )
        assert record2["rounds"][0]["grounded"] is False

    def test_multihop_anchor_requires_each_source(self):
        question = _rcb_question(
            "rm1",
            bucket="multihop_cross_doc",
            sources=("a.md", "b.md"),
            anchors=("alpha anchor appears here", "beta anchor appears here"),
        )
        partial = [
            _res("c1", "a.md", "alpha anchor appears here"),
            _res("c2", "b.md", "nothing relevant"),
        ]
        record = runner.run_question(
            runner.GROUP_HYBRID_PROD, question, _hybrid_components(partial), collection="c", runs=1
        )
        assert record["rounds"][0]["anchor_hit_norm"] == 0.0
        full = partial + [_res("c3", "b.md", "and beta anchor appears here too", score=0.8)]
        record2 = runner.run_question(
            runner.GROUP_HYBRID_PROD, question, _hybrid_components(full), collection="c", runs=1
        )
        assert record2["rounds"][0]["anchor_hit_norm"] == 1.0

    def test_stratum_less_output_unchanged(self):
        """题集无 stratum：records / rounds / outcome 均无 RCB 新键（SB 口径逐字一致）。"""
        results = [_res("c1", "a.md", "default model is bge reranker model v2 m3 ok")]
        record = runner.run_question(
            runner.GROUP_HYBRID_PROD, _rcb_question(stratum=None), _hybrid_components(results), collection="c"
        )
        assert set(record.keys()) == {"question_id", "bucket", "group", "rounds"}
        rr = record["rounds"][0]
        assert "anchor_hit_norm" not in rr
        assert "grounded" not in rr
        assert "evidence_pairs" not in rr["outcome"]


class TestRunBenchmarkStratum:
    def test_error_record_carries_stratum(self, monkeypatch):
        components = {runner.GROUP_CLOSED_BOOK: {"llm": object()}}

        def boom(llm, question):
            raise ValueError("backend down")

        monkeypatch.setattr(runner, "run_closed_book", boom)
        records = runner.run_benchmark(
            [_rcb_question("qe1")], components, groups=[runner.GROUP_CLOSED_BOOK], collection="c", runs=1
        )
        assert records[0]["status"] == "error"
        assert records[0]["stratum"] == "repo"
        assert records[0]["answerable"] is True


def _agg_round(**overrides):
    base = {
        "answer": "ans",
        "sources": ["a.md"],
        "em": True,
        "token_f1": 1.0,
        "judge_correct": True,
        "judge_indeterminate": False,
        "refusal": False,
        "precision@1": 1.0,
        "precision@3": 1.0,
        "precision@5": 1.0,
        "recall@3": 1.0,
        "recall@5": 1.0,
        "recall@10": 1.0,
        "mrr": 1.0,
        "ndcg@5": 1.0,
        "all_supporting_recall@5": 1.0,
        "anchor_coverage": 1.0,
        "anchor_hit_norm": 1.0,
        "grounded": True,
        "elapsed_ms": 10.0,
        "outcome": {},
    }
    base.update(overrides)
    return base


def _agg_record(qid, group, rounds, *, stratum=None, bucket="exact_identifier", answerable=True):
    record = {"question_id": qid, "bucket": bucket, "group": group, "rounds": rounds}
    if stratum is not None:
        record["stratum"] = stratum
        record["answerable"] = answerable
    return record


class TestAggregateStratum:
    def test_stratum_filter_and_output_key(self):
        records = [
            _agg_record("q1", "Hybrid-Prod", [_agg_round()] * 3, stratum="repo"),
            _agg_record("q2", "Hybrid-Prod", [_agg_round()] * 3, stratum="tenk"),
        ]
        repo_summary = runner.aggregate(records, group="Hybrid-Prod", stratum="repo")
        assert repo_summary["questions"] == 1
        assert repo_summary["stratum"] == "repo"
        tenk_summary = runner.aggregate(records, group="Hybrid-Prod", stratum="tenk")
        assert tenk_summary["questions"] == 1
        # 层 × 桶
        bucket_summary = runner.aggregate(
            records, group="Hybrid-Prod", stratum="tenk", bucket="exact_identifier"
        )
        assert bucket_summary["questions"] == 1
        assert runner.aggregate(records, group="Hybrid-Prod", stratum="hotpotqa")["questions"] == 0
        # 无 stratum 参数：全量（旧口径，输出无 stratum 键）
        all_summary = runner.aggregate(records, group="Hybrid-Prod")
        assert all_summary["questions"] == 2
        assert "stratum" not in all_summary

    def test_anchor_hit_norm_and_grounded_aggregated(self):
        records = [_agg_record("q1", "Hybrid-Prod", [_agg_round()] * 3, stratum="tenk")]
        summary = runner.aggregate(records, group="Hybrid-Prod", stratum="tenk")
        assert summary["metrics"]["anchor_hit_norm"]["mean"] == 1.0
        assert summary["metrics"]["grounded"]["mean"] == 1.0
        # grounded 无判定轮（全 None）→ 不出现在 metrics
        records_none = [
            _agg_record("q2", "Hybrid-Prod", [_agg_round(grounded=None, judge_correct=None)] * 3, stratum="tenk")
        ]
        summary2 = runner.aggregate(records_none, group="Hybrid-Prod", stratum="tenk")
        assert "grounded" not in summary2["metrics"]


class TestBinarySeriesRcb:
    def test_stratum_answerable_and_none_filters(self):
        records = [
            _agg_record("q1", "Hybrid-Prod", [_agg_round(anchor_hit_norm=1.0)] * 3, stratum="tenk"),
            _agg_record("q2", "Hybrid-Prod", [_agg_round(anchor_hit_norm=0.0)] * 3, stratum="tenk"),
            _agg_record("q3", "Hybrid-Prod", [_agg_round()] * 3, stratum="tenk"),
            _agg_record("q4", "Hybrid-Prod", [_agg_round()] * 3, stratum="repo"),
        ]
        records[2]["answerable"] = False
        series = runner._binary_series(
            records, "Hybrid-Prod", "anchor_hit_norm", stratum="tenk", answerable_only=True
        )
        assert set(series) == {"q1", "q2"}
        # answerable_only=False / stratum=None 恢复旧口径
        assert runner._binary_series(records, "Hybrid-Prod", "anchor_hit_norm")["q3"] is True

    def test_all_none_rounds_exclude_question(self):
        records = [
            _agg_record("q5", "Hybrid-Prod", [_agg_round(anchor_hit_norm=None)] * 3, stratum="tenk")
        ]
        assert (
            runner._binary_series(
                records, "Hybrid-Prod", "anchor_hit_norm", stratum="tenk", answerable_only=True
            )
            == {}
        )


class TestApplyJudgeScoresNull:
    def test_null_preserved_and_bool_coerced(self, tmp_path):
        records = [
            {
                "question_id": "q1",
                "group": "Hybrid-Prod",
                "rounds": [{"judge_correct": None}, {"judge_correct": None}],
            }
        ]
        scores = tmp_path / "judge_scores.jsonl"
        scores.write_text(
            "\n".join(
                [
                    json.dumps({"question_id": "q1", "group": "Hybrid-Prod", "round": 0, "judge_correct": None}),
                    json.dumps({"question_id": "q1", "group": "Hybrid-Prod", "round": 1, "judge_correct": True}),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        patched = runner.apply_judge_scores(records, scores)
        assert patched == 2
        assert records[0]["rounds"][0]["judge_correct"] is None
        assert records[0]["rounds"][1]["judge_correct"] is True


class TestRunnerCliStratum:
    def test_dry_run_with_stratum_questions_writes_strata(self, tmp_path):
        questions = tmp_path / "rcb_questions.jsonl"
        question = {
            "id": "rcb-dry-001",
            "bucket": "exact_identifier",
            "lang": "en",
            "question": "which commit version does the repo layer use here",
            "expected_sources": ["doc0.md"],
            "evidence_anchors": ["dry run evidence for which commit"],
            "reference_answer": "doc0",
            "answerable": True,
            "source_format": "md",
            "stratum": "repo",
        }
        questions.write_text(json.dumps(question, ensure_ascii=False) + "\n", encoding="utf-8")
        manifest = tmp_path / "manifest.json"
        manifest.write_text("{}", encoding="utf-8")
        code = runner.main(
            [
                "--dry-run",
                "--questions", str(questions),
                "--output-dir", str(tmp_path / "out"),
                "--run-id", "r1",
                "--runs", "1",
                "--snapshot-manifest", str(manifest),
            ]
        )
        assert code == 0
        records = [
            json.loads(line)
            for line in (tmp_path / "out" / "r1" / "records.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        hybrid = [r for r in records if r["group"] == "Hybrid-Prod"][0]
        assert hybrid["stratum"] == "repo" and hybrid["answerable"] is True
        assert hybrid["rounds"][0]["anchor_hit_norm"] == 1.0  # doc0.md 证据命中锚点
        summary = json.loads((tmp_path / "out" / "r1" / "summary.json").read_text(encoding="utf-8"))
        assert "strata" in summary
        assert summary["strata"]["repo"]["groups"]
        assert "exact_identifier" in summary["strata"]["repo"]["buckets"]
        config = json.loads((tmp_path / "out" / "r1" / "config_snapshot.json").read_text(encoding="utf-8"))
        assert config["snapshot_manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()

    def test_dry_run_without_stratum_has_no_strata(self, tmp_path):
        code = runner.main(
            ["--dry-run", "--output-dir", str(tmp_path / "out"), "--run-id", "r2", "--runs", "1"]
        )
        assert code == 0
        summary = json.loads((tmp_path / "out" / "r2" / "summary.json").read_text(encoding="utf-8"))
        assert "strata" not in summary


# ---------------------------------------------------------------------------
# RCB3：summarize（18 项检验统一 Holm）与 spot-check（按层 × 标签）
# ---------------------------------------------------------------------------


MANIFEST_SHA = "a" * 64


def _sum_round(*, asr=1.0, anchor=1.0, judge=True):
    return {
        "answer": "ans",
        "sources": ["a.md"],
        "em": True,
        "token_f1": 1.0,
        "refusal": False,
        "all_supporting_recall@5": asr,
        "anchor_hit_norm": anchor,
        "judge_correct": judge,
        "judge_indeterminate": judge is None,
        "elapsed_ms": 10.0,
        "outcome": {},
    }


def _sum_record(qid, group, stratum, *, bucket="exact_identifier", answerable=True, rounds=None):
    return {
        "question_id": qid,
        "bucket": bucket,
        "group": group,
        "stratum": stratum,
        "answerable": answerable,
        "rounds": rounds if rounds is not None else [_sum_round()] * 3,
    }


def _write_run(run_dir: Path, *, records, collection="sb_rcb1-merged", git_head="abc1234", manifest_sha=MANIFEST_SHA, scores=()):
    run_dir.mkdir(parents=True, exist_ok=True)
    config = {
        "collection": collection,
        "git_head": git_head,
        "snapshot_manifest_sha256": manifest_sha,
        "questions_sha256": "q" * 64,
    }
    (run_dir / "config_snapshot.json").write_text(json.dumps(config), encoding="utf-8")
    (run_dir / "records.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8"
    )
    (run_dir / "judge_scores.jsonl").write_text(
        "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in scores), encoding="utf-8"
    )


def _default_runs(tmp_path: Path) -> list[Path]:
    """三个 run 目录：每层 Prod 全对、FAST 全错、DEEP 全对；repo 含 1 道不可答题。"""
    prod, fast, deep = "Hybrid-Prod", "Sirchmunk-FAST", "Sirchmunk-DEEP"
    repo_records = [
        _sum_record("rq1", g, "repo", rounds=[_sum_round(asr=1.0 if g == prod else 0.0)] * 3)
        for g in (prod, fast, deep)
    ] + [
        _sum_record("rq2", g, "repo", answerable=False, rounds=[_sum_round(judge=None)] * 3)
        for g in (prod, fast)
    ]
    tenk_records = [
        _sum_record(
            "tq1",
            g,
            "tenk",
            rounds=[_sum_round(anchor=1.0 if g in (prod, deep) else 0.0)] * 3,
        )
        for g in (prod, fast, deep)
    ]
    hotpot_records = [
        _sum_record("hq1", g, "hotpotqa", bucket="bridge", rounds=[_sum_round(asr=1.0 if g == prod else 0.0)] * 3)
        for g in (prod, fast)
    ] + [
        # 真正的 indeterminate：可答、已判定（有非 None 轮）但部分轮为 null
        _sum_record(
            "hq2",
            g,
            "hotpotqa",
            bucket="comparison",
            rounds=[_sum_round(asr=1.0), _sum_round(asr=1.0, judge=None), _sum_round(asr=1.0)],
        )
        for g in (prod, fast)
    ]
    run_specs = [
        ("run-repo", repo_records),
        ("run-tenk", tenk_records),
        ("run-hotpotqa", hotpot_records),
    ]
    run_dirs = []
    for name, records in run_specs:
        run_dir = tmp_path / name
        _write_run(run_dir, records=records)
        run_dirs.append(run_dir)
    return run_dirs


class TestSummarize:
    def test_18_tests_unified_holm_answerable_only(self, tmp_path):
        run_dirs = _default_runs(tmp_path)
        summary = rcb.summarize(run_dirs)
        tests = summary["tests"]
        assert len(tests) == 18
        by_key = {(t["stratum"], t["group_a"], t["group_b"], t["metric"]): t for t in tests}
        # repo 层 L1：可答题只有 rq1（rq2 不可答被排除）→ n=1，a_only=1
        repo_l1 = by_key[("repo", "Hybrid-Prod", "Sirchmunk-FAST", "all_supporting_recall@5")]
        assert repo_l1["n"] == 1 and repo_l1["a_only"] == 1 and repo_l1["b_only"] == 0
        # tenk 层 L1 指标是 anchor_hit_norm（D10），FAST 全 0 → 1:0
        tenk_l1 = by_key[("tenk", "Hybrid-Prod", "Sirchmunk-FAST", "anchor_hit_norm")]
        assert tenk_l1["n"] == 1 and tenk_l1["a_only"] == 1
        # hotpotqa 层 L1 用 all_supporting_recall@5
        hotpot_l1 = by_key[("hotpotqa", "Hybrid-Prod", "Sirchmunk-FAST", "all_supporting_recall@5")]
        assert hotpot_l1["a_only"] == 1
        # L2 三层都是 judge_accuracy，且 Holm 已回填
        assert {t["metric"] for t in tests} == {"all_supporting_recall@5", "anchor_hit_norm", "judge_accuracy"}
        assert all("p_holm" in t and t["p_holm"] >= t["p_mcnemar"] for t in tests)
        # 按（层 ×）组/桶聚合与 indeterminate 单列（rq2 不可答、judge 未运行，
        # 不算 indeterminate；hq2 可答且已判定、1/3 轮 null → 2 组 × 1 轮）
        assert summary["strata"]["repo"]["indeterminate_rounds"] == 0
        assert summary["strata"]["hotpotqa"]["indeterminate_rounds"] == 2
        assert [g["group"] for g in summary["strata"]["tenk"]["groups"]] == [
            "Hybrid-Prod",
            "Sirchmunk-DEEP",
            "Sirchmunk-FAST",
        ]
        assert summary["snapshot_manifest_sha256"] == MANIFEST_SHA

    def test_official_em_f1_uses_article_stripping(self, tmp_path):
        run_dir = tmp_path / "run-hotpotqa"
        records = [
            _sum_record(
                "hq1",
                "Hybrid-Prod",
                "hotpotqa",
                bucket="bridge",
                rounds=[
                    _sum_round(asr=1.0, judge=True),
                    _sum_round(asr=1.0, judge=True),
                    _sum_round(asr=1.0, judge=True),
                ],
            )
        ]
        for rr in records[0]["rounds"]:
            rr["answer"] = "the Seine"
        _write_run(run_dir, records=records)
        questions_by_id = {"hq1": {"reference_answer": "Seine", "answerable": True, "stratum": "hotpotqa"}}
        summary = rcb.summarize([run_dir], questions_by_id=questions_by_id)
        official = summary["strata"]["hotpotqa"]["official_em_f1"]["Hybrid-Prod"]
        # 官方口径去冠词后 "the Seine" == "Seine"（运行器自带 EM 会判 0，SBF4 发现）
        assert official["official_em_majority_rate"] == 1.0
        assert official["official_token_f1_mean"] == 1.0
        assert official["questions"] == 1

    def test_disagreeing_runs_fail(self, tmp_path):
        run_dirs = _default_runs(tmp_path)
        good = rcb.summarize(run_dirs)
        assert good["collection"] == "sb_rcb1-merged"
        # collection 不一致
        other = tmp_path / "run-other"
        _write_run(other, records=[_sum_record("x1", "Hybrid-Prod", "repo")], collection="sb_other")
        with pytest.raises(rcb.CorpusBuildError, match="collection"):
            rcb.summarize([*run_dirs, other])
        # manifest SHA 缺失
        no_manifest = tmp_path / "run-nomanifest"
        _write_run(no_manifest, records=[_sum_record("x1", "Hybrid-Prod", "repo")], manifest_sha="")
        with pytest.raises(rcb.CorpusBuildError, match="snapshot_manifest_sha256"):
            rcb.summarize([no_manifest])
        # 与期望 manifest 不一致
        with pytest.raises(rcb.CorpusBuildError, match="mismatch"):
            rcb.summarize(run_dirs, expected_manifest_sha256="b" * 64)

    def test_git_head_may_differ_when_settings_identical(self, tmp_path):
        # §3.6 一致性门比较配置快照本体，不比较 git_head：分层长跑跨 docs-only
        # 提交时各层记录的 HEAD 合法不同（RCB5 实测勘误）。
        run_dirs = []
        for i, head in enumerate(("aaa1111", "bbb2222", "ccc3333")):
            run_dir = tmp_path / f"run-head{i}"
            _write_run(run_dir, records=[_sum_record(f"x{i}", "Hybrid-Prod", "repo")], git_head=head)
            run_dirs.append(run_dir)
        summary = rcb.summarize(run_dirs)
        # 只造了 repo 层记录 → 3 组对比 × 2 指标 = 6 项；关键是不再因 git_head 不同而失败
        assert len(summary["tests"]) == 6

    def test_disagreeing_settings_payload_fails(self, tmp_path):
        run_dir_a = tmp_path / "run-a"
        run_dir_b = tmp_path / "run-b"
        _write_run(run_dir_a, records=[_sum_record("x1", "Hybrid-Prod", "repo")])
        _write_run(run_dir_b, records=[_sum_record("x2", "Hybrid-Prod", "repo")])
        config = json.loads((run_dir_b / "config_snapshot.json").read_text(encoding="utf-8"))
        config["settings"] = {"llm.model": "other-model"}
        (run_dir_b / "config_snapshot.json").write_text(json.dumps(config), encoding="utf-8")
        with pytest.raises(rcb.CorpusBuildError, match="settings payload"):
            rcb.summarize([run_dir_a, run_dir_b])

    def test_duplicate_pair_rows_dedup_last_wins(self, tmp_path):
        # RCB5 实测勘误：--resume 补跑留同一 (question, group) 的旧 error 行 +
        # 新 ok 行；summarize 必须按 last-wins 去重，errored 计数不虚增。
        run_dir = tmp_path / "run-dup"
        old_err = dict(_sum_record("x1", "Sirchmunk-FAST", "repo"))
        old_err["status"] = "error"
        old_err["error"] = "agentic search failed: AgenticSearchTimeoutError"
        old_err["rounds"] = []
        new_ok = _sum_record("x1", "Sirchmunk-FAST", "repo")
        _write_run(run_dir, records=[old_err, new_ok])
        summary = rcb.summarize([run_dir])
        fast = next(g for g in summary["strata"]["repo"]["groups"] if g["group"] == "Sirchmunk-FAST")
        assert fast["errored"] == 0 and fast["questions"] == 1

    def test_record_missing_stratum_fails(self, tmp_path):
        run_dir = tmp_path / "run-bad"
        bad = _sum_record("x1", "Hybrid-Prod", "repo")
        del bad["stratum"]
        _write_run(run_dir, records=[bad])
        with pytest.raises(rcb.CorpusBuildError, match="stratum"):
            rcb.summarize([run_dir])


class TestSpotCheckLayered:
    def _env(self, tmp_path: Path, *, n_repo=20, n_tenk=10):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        questions: dict[str, dict] = {}
        entries, verdicts = [], []
        counter = 0
        for stratum, count in (("repo", n_repo), ("tenk", n_tenk)):
            for i in range(count):
                qid = f"{stratum}-q{i}"
                label = f"Response-{'A' if i % 2 == 0 else 'B'}"
                questions[qid] = {"answerable": True, "stratum": stratum}
                entries.append(
                    {"label": label, "question_id": qid, "question": f"问题 {counter}？", "round": 0, "answer": "答"}
                )
                verdicts.append({"label": label, "question_id": qid, "round": 0, "judge_correct": True})
                counter += 1
        # 不可答题与未判定条目不进样本
        questions["repo-unans"] = {"answerable": False, "stratum": "repo"}
        entries.append({"label": "Response-A", "question_id": "repo-unans", "question": "x", "round": 0, "answer": "y"})
        questions["repo-unjudged"] = {"answerable": True, "stratum": "repo"}
        entries.append({"label": "Response-A", "question_id": "repo-unjudged", "question": "x", "round": 0, "answer": "y"})
        (run_dir / "blind_review.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8"
        )
        (run_dir / "judge_verdicts.jsonl").write_text(
            "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in verdicts), encoding="utf-8"
        )
        return run_dir, questions

    def test_layered_minimum_stratified_and_reproducible(self, tmp_path):
        run_dir, questions = self._env(tmp_path)
        result = rcb.spot_check(run_dir, questions)
        # ≥15%：repo ⌈20×0.15⌉=3，tenk ⌈10×0.15⌉=2
        assert result["minimums"] == {"repo": 3, "tenk": 2}
        assert result["per_stratum"] == {"repo": 3, "tenk": 2}
        assert result["sample"] == 5
        rows = [
            json.loads(line)
            for line in (run_dir / "spot_check_layered_sample.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert all(row["stratum"] in ("repo", "tenk") for row in rows)
        assert all(row["question_id"] not in ("repo-unans", "repo-unjudged") for row in rows)
        ids = json.loads((run_dir / "spot_check_layered_ids.json").read_text(encoding="utf-8"))
        assert len(ids) == 5 and all(len(entry) == 4 for entry in ids)
        # 固定 seed 可复现
        again = rcb.spot_check(run_dir, questions)
        assert (run_dir / "spot_check_layered_sample.jsonl").read_text(encoding="utf-8") == (
            run_dir / "spot_check_layered_sample.jsonl"
        ).read_text(encoding="utf-8")
        assert again["sample"] == 5

    def test_unknown_question_fails(self, tmp_path):
        run_dir, questions = self._env(tmp_path)
        del questions["repo-q0"]
        with pytest.raises(rcb.CorpusBuildError, match="missing from question set"):
            rcb.spot_check(run_dir, questions)


class TestRcbCliSummarizeSpotCheck:
    def test_summarize_and_spot_check_end_to_end(self, tmp_path):
        run_dirs = _default_runs(tmp_path / "runs")
        out = tmp_path / "rcb_summary.json"
        code = rcb.main(
            [
                "summarize",
                "--run-dirs", str(run_dirs[0]),
                "--run-dirs", str(run_dirs[1]),
                "--run-dirs", str(run_dirs[2]),
                "--out", str(out),
            ]
        )
        assert code == 0
        summary = json.loads(out.read_text(encoding="utf-8"))
        assert len(summary["tests"]) == 18
        # spot-check：题集文件 + run 目录
        questions_file = tmp_path / "questions.jsonl"
        rows = []
        for stratum, count in (("repo", 20), ("tenk", 10)):
            for i in range(count):
                rows.append(
                    {
                        "id": f"{stratum}-q{i}",
                        "bucket": "exact_identifier",
                        "lang": "zh",
                        "question": f"问题 {stratum} {i} 是什么？",
                        "expected_sources": ["a.md"],
                        "evidence_anchors": ["锚点文本"],
                        "reference_answer": "答",
                        "answerable": True,
                        "source_format": "md",
                        "stratum": stratum,
                    }
                )
        questions_file.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
        # run 目录里需要 blind_review / judge_verdicts（与 spot-check 对齐）
        run_dir = run_dirs[0]
        entries, verdicts = [], []
        for stratum, count in (("repo", 20), ("tenk", 10)):
            for i in range(count):
                label = f"Response-{'A' if i % 2 == 0 else 'B'}"
                entries.append(
                    {"label": label, "question_id": f"{stratum}-q{i}", "question": "问题？", "round": 0, "answer": "答"}
                )
                verdicts.append({"label": label, "question_id": f"{stratum}-q{i}", "round": 0, "judge_correct": True})
        (run_dir / "blind_review.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8"
        )
        (run_dir / "judge_verdicts.jsonl").write_text(
            "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in verdicts), encoding="utf-8"
        )
        code = rcb.main(
            ["spot-check", "--run-dir", str(run_dir), "--questions", str(questions_file)]
        )
        assert code == 0
        assert (run_dir / "spot_check_layered_sample.jsonl").is_file()

    def test_summarize_cli_error_returns_1(self, tmp_path):
        run_dir = tmp_path / "run-empty"
        run_dir.mkdir()
        code = rcb.main(["summarize", "--run-dirs", str(run_dir), "--out", str(tmp_path / "s.json")])
        assert code == 1


# ---------------------------------------------------------------------------
# RCB3：摄取 --config-source git:HEAD（D5，注入 fake git 读取函数）
# ---------------------------------------------------------------------------


ingest = importlib.import_module("benchmark_ingest_sb_corpus")


class TestIngestConfigSource:
    def test_workspace_reads_file_no_commit(self, tmp_path):
        root = tmp_path / "repo"
        (root / "config").mkdir(parents=True)
        (root / "config" / "settings.yaml").write_text("llm:\n  model: x\n", encoding="utf-8")
        text, commit = ingest.read_config_text("workspace", repo_root=root)
        assert text == "llm:\n  model: x\n"
        assert commit is None

    def test_git_head_uses_injected_runner(self):
        calls = []

        def fake_git(args, repo_root):
            calls.append(args)
            if "show" in args:
                return SimpleNamespace(stdout="persist_path: ./data/db/chroma\n")
            return SimpleNamespace(stdout="deadbeef123\n")

        text, commit = ingest.read_config_text("git:HEAD", runner=fake_git)
        assert commit == "deadbeef123"
        assert "persist_path: ./data/db/chroma" in text
        assert calls == [
            ["git", "show", "HEAD:config/settings.yaml"],
            ["git", "rev-parse", "HEAD"],
        ]

    def test_unknown_source_raises(self):
        with pytest.raises(ValueError, match="config-source"):
            ingest.read_config_text("git:main")

    def test_overrides_collection_and_allowed_roots(self):
        config = (
            "vector_store:\n"
            "  persist_path: ./data/db/chroma\n"
            "agentic_search:\n"
            "  allowed_roots:\n"
            "    - ./data/documents\n"
            "    - ./data/uploads\n"
            "  denied_substrings:\n"
            "    - ../\n"
        )
        out, error = ingest.apply_benchmark_overrides(config, collection="sb_rcb1-merged")
        assert error is None
        assert "collection: sb_rcb1-merged" in out
        assert "- .   # SB: snapshot root" in out
        assert "./data/documents" not in out

    def test_overrides_sidecar_url_and_missing_anchor(self):
        config = (
            "vector_store:\n"
            "  persist_path: ./data/db/chroma\n"
            "agentic_search:\n"
            "  base_url: http://127.0.0.1:8584\n"
            "  allowed_roots:\n"
            "    - ./data/documents\n"
            "    - ./data/uploads\n"
            "  denied_substrings:\n"
            "    - ../\n"
        )
        out, error = ingest.apply_benchmark_overrides(
            config, collection="c", sidecar_url="http://127.0.0.1:8599"
        )
        assert error is None
        assert "base_url: http://127.0.0.1:8599" in out
        _, missing = ingest.apply_benchmark_overrides("nothing", collection="c")
        assert missing is not None and "persist_path" in missing


# ---------------------------------------------------------------------------
# RCB4：摄取按层统计 + 门控编排（注入 fake runner / hash / head，零真实摄取）
# ---------------------------------------------------------------------------


class TestIngestStrataStats:
    """``strata_stats`` 纯函数：manifest 带 stratum 才统计，SB2 输出不受影响。"""

    @staticmethod
    def _files():
        return [
            {"path": "repo/a.md", "stratum": "repo", "bytes": 400},
            {"path": "hotpotqa/b.md", "stratum": "hotpotqa", "bytes": 300},
            {"path": "hotpotqa/c.md", "stratum": "hotpotqa", "bytes": 101},
            {"path": "tenk/d.pdf", "stratum": "tenk", "bytes": 800},
        ]

    def test_no_stratum_returns_none(self):
        assert ingest.strata_stats([{"path": "a.md", "bytes": 10}], ["a.md"], root=Path("/x")) is None

    def test_per_stratum_files_bytes_chunks_and_token_bound(self):
        chunks = ["repo/a.md", "hotpotqa/b.md", "hotpotqa/b.md", "tenk/d.pdf"]
        stats = ingest.strata_stats(self._files(), chunks, root=Path("/x"))
        assert stats == {
            "repo": {"files": 1, "raw_bytes": 400, "chunks": 1, "embedding_token_lower_bound": 100},
            "hotpotqa": {"files": 2, "raw_bytes": 401, "chunks": 2, "embedding_token_lower_bound": 100},
            "tenk": {"files": 1, "raw_bytes": 800, "chunks": 1, "embedding_token_lower_bound": 200},
        }

    def test_absolute_chunk_source_relativized_unknown_recorded(self):
        stats = ingest.strata_stats(self._files(), ["/x/repo/a.md", "/elsewhere/z.md"], root=Path("/x"))
        assert stats["repo"]["chunks"] == 1
        assert stats["unknown"]["chunks"] == 1

    def test_unknown_dropped_when_empty(self):
        stats = ingest.strata_stats(self._files(), [], root=Path("/x"))
        assert "unknown" not in stats

    def test_manifest_files_selected_by_consistency_set(self):
        """main() 传入的是 path 串列表（consistency_files），选层前须按 path 映射回
        manifest 字典——回归：RCB4 首版直接把 path 串列表传给 strata_stats，导致
        ``strata`` 恒为 null（门控实测发现）。"""
        files = self._files()
        selected = ingest.manifest_files_for_consistency(files, ["repo/a.md", "tenk/d.pdf", "not/in/manifest.md"])
        assert [f["path"] for f in selected] == ["repo/a.md", "tenk/d.pdf"]
        # d0 全量：全部 manifest 文件入选
        assert ingest.manifest_files_for_consistency(files, [f["path"] for f in files]) == files


class TestRcbIngestGate:
    """``run_ingest`` 编排：D8 门、前置校验、指纹一致、提交号与 HEAD 一致。"""

    @staticmethod
    def _store(tmp_path, files=None, counts=None):
        if files is None:
            use_counts = counts if counts is not None else rcb.EXPECTED_COUNTS
            files = [
                {"path": f"{stratum}/f{i}.md", "stratum": stratum, "bytes": 10}
                for stratum, n in use_counts.items()
                for i in range(n)
            ]
        store = tmp_path / "rcb1-merged"
        store.mkdir(exist_ok=True)
        (store / "manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
        return store

    @staticmethod
    def _write_ingest_report(store, commit="abc123"):
        (store / "sb2_ingest_report.json").write_text(
            json.dumps({"config_source_git_commit": commit}, ensure_ascii=False), encoding="utf-8"
        )

    @staticmethod
    def _fake_runner(returncode=0, stderr=""):
        calls = []

        def runner(cmd, capture_output, text):
            calls.append(cmd)
            return SimpleNamespace(returncode=returncode, stdout="", stderr=stderr)

        return runner, calls

    def test_refuses_without_confirm_budget(self, tmp_path):
        store = self._store(tmp_path)
        runner, calls = self._fake_runner()
        code, record = rcb.run_ingest(
            store_root=store, confirm_budget=False, runner=runner, repo_root=tmp_path
        )
        assert code == 2
        assert "D8" in record["error"] and "confirm-budget" in record["error"]
        assert calls == []
        assert not (tmp_path / "cache" / "benchmarks" / "rcb" / "rcb_ingest_report.json").exists()

    def test_missing_manifest_returns_2(self, tmp_path):
        code, record = rcb.run_ingest(
            store_root=tmp_path / "nope", confirm_budget=True, runner=self._fake_runner()[0],
            repo_root=tmp_path,
        )
        assert code == 2 and "missing" in record["error"]

    def test_stratum_count_mismatch_and_missing_stratum(self, tmp_path):
        counts = dict(rcb.EXPECTED_COUNTS)
        counts["repo"] += 1
        code, record = rcb.run_ingest(
            store_root=self._store(tmp_path, counts=counts), confirm_budget=True,
            runner=self._fake_runner()[0], repo_root=tmp_path,
        )
        assert code == 2 and "stratum file counts" in record["error"]
        code, record = rcb.run_ingest(
            store_root=self._store(
                tmp_path, files=[{"path": "a.md", "bytes": 1}]
            ),
            confirm_budget=True, runner=self._fake_runner()[0], repo_root=tmp_path,
        )
        assert code == 2 and "without stratum" in record["error"]

    def test_success_writes_gate_record(self, tmp_path):
        store = self._store(tmp_path)
        self._write_ingest_report(store)
        runner, calls = self._fake_runner()
        code, record = rcb.run_ingest(
            store_root=store, confirm_budget=True, runner=runner,
            hash_snapshot=lambda: "fp", head_reader=lambda: "abc123", repo_root=tmp_path,
        )
        assert code == 0 and record["rcb4_gate"] is True
        assert record["production_data_db_before"] == record["production_data_db_after"] == "fp"
        assert record["production_data_db_unchanged"] is True
        assert record["git_head"] == "abc123"
        assert record["config_commit_matches_head"] is True
        assert record["stratum_file_counts"] == rcb.EXPECTED_COUNTS
        assert record["embedding_token_lower_bound"] == 516 * 10 // 4
        assert record["ingest_report"]["config_source_git_commit"] == "abc123"
        # 子进程命令：git:HEAD + 专用 collection
        assert calls and "--config-source" in calls[0] and "git:HEAD" in calls[0]
        assert calls[0][calls[0].index("--collection") + 1] == rcb.INGEST_COLLECTION
        out = json.loads(
            (tmp_path / "cache" / "benchmarks" / "rcb" / "rcb_ingest_report.json").read_text(encoding="utf-8")
        )
        assert out["rcb4_gate"] is True

    def test_commit_mismatch_returns_1(self, tmp_path):
        store = self._store(tmp_path)
        self._write_ingest_report(store, commit="stale")
        code, record = rcb.run_ingest(
            store_root=store, confirm_budget=True, runner=self._fake_runner()[0],
            hash_snapshot=lambda: "fp", head_reader=lambda: "abc123", repo_root=tmp_path,
        )
        assert code == 1
        assert record["config_commit_matches_head"] is False
        assert record["rcb4_gate"] is False

    def test_production_hash_changed_returns_1(self, tmp_path):
        store = self._store(tmp_path)
        self._write_ingest_report(store)
        hashes = iter(["before", "after-different"])
        code, record = rcb.run_ingest(
            store_root=store, confirm_budget=True, runner=self._fake_runner()[0],
            hash_snapshot=lambda: next(hashes), head_reader=lambda: "abc123", repo_root=tmp_path,
        )
        assert code == 1
        assert record["production_data_db_unchanged"] is False

    def test_ingest_subprocess_failure_returns_1(self, tmp_path):
        store = self._store(tmp_path)
        runner, _ = self._fake_runner(returncode=1, stderr="boom")
        code, record = rcb.run_ingest(
            store_root=store, confirm_budget=True, runner=runner,
            hash_snapshot=lambda: "fp", head_reader=lambda: "abc123", repo_root=tmp_path,
        )
        assert code == 1
        assert record["ingest_returncode"] == 1
        assert "boom" in record["ingest_stderr_tail"]

    def test_cli_refuses_without_confirm_budget(self, tmp_path):
        store = self._store(tmp_path)
        code = rcb.main(["ingest", "--store-root", str(store)])
        assert code == 2
