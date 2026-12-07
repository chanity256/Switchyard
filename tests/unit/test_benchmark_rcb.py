"""``scripts/benchmark_rcb.py`` 单元测试（RCB1 语料快照与 HotpotQA 续抽）。

纯离线：tmp_path 内搭建小型三层来源 fixture（SB1 store + manifest、SBF
hotpotqa corpus + manifest、tenk PDFs + LB1 manifest、6 题 HotpotQA 数据集），
覆盖：白名单内逐文件复制与 SHA256 交叉校验、哈希不符 / 缺失 / 白名单外 /
排除清单路径均失败、manifest 含 stratum、新根下无 data/db；HotpotQA 续抽
保留冻结 25 题、显式 13/12（测试用小数量注入）、固定 seed 可复现、原
manifest 标题与文件名逐字不变、slug 冲突追加后缀。零网络、零真实模型、
零外部数据（不读真实缓存）。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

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
