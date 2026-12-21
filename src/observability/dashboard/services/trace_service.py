"""TraceService：解析 trace 日志，按 trace_type 分类（阶段 G5）。

路径以 ``.jsonl`` 结尾为单文件；否则为按日目录，读取其中全部
``traces-YYYY-MM-DD.jsonl``（LOGGING_SPEC 3.4）。
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from core.settings import Settings
from core.trace.token_usage import EXTENSION_TOKEN_KEYS, TOKEN_KEYS, normalize_usage, token_int
from observability.log_files import TRACE_FILE_PREFIX, TRACE_FILE_SUFFIX, is_single_file, resolve_log_path

__all__ = ["KNOWN_SOURCES", "SOURCE_DEFAULT", "TraceService"]

_DEFAULT_TRACES = Path("logs/traces")

#: 来源标签：``metadata.routes`` 缺省（CLI / query_knowledge_hub）为 default。
SOURCE_DEFAULT = "default"
#: 页面筛选器固定提供的来源（即使当前日志里还没有该来源的 trace）。
KNOWN_SOURCES: tuple[str, ...] = (SOURCE_DEFAULT, "agentic", "chat")

#: 直接读 ``token_usage`` 字典的阶段 → 类别（TOKEN_USAGE_STATS_SPEC §3.4 来源映射）。
_TOKEN_USAGE_CATEGORIES: dict[str, str] = {
    "chat_history": "llm",
    "chat_rewrite": "llm",
    "rerank": "llm",
    "evaluation": "llm",
    "dense_retrieval": "embedding",
    "embedding": "embedding",
}
#: sidecar 回传汇总字段的阶段（``llm_call_count`` / ``total_llm_tokens``）。
_SIDECAR_TOKEN_STAGES = frozenset({"agentic_search", "tree_search"})


#: ``token_usage`` 字典里合法的归一 token 键：三项在前、扩展键在后（TUF2/D3）。
_TOKEN_SUMMARY_KEYS = (*TOKEN_KEYS, *EXTENSION_TOKEN_KEYS)


def _token_usage_tokens(token_usage: Any) -> dict[str, int]:
    """从调用方写入的 ``token_usage`` 字典里读出实际出现的归一 token 键。"""
    tokens: dict[str, int] = {}
    if isinstance(token_usage, dict):
        for key in _TOKEN_SUMMARY_KEYS:
            value = token_int(token_usage.get(key))
            if value is not None:
                tokens[key] = value
    return tokens


def _source_value(item: dict[str, Any], details: dict[str, Any], key: str) -> Any:
    """阶段记录取值：``details`` 子字典优先、阶段记录顶层兜底。

    ``TraceContext.record_stage(stage, **data)`` 把 kwargs 放在阶段记录顶层：
    Chat 引擎的 ``mode_routing`` / ``chat_history`` / ``chat_rewrite`` /
    ``chat_generation`` 与 LLM 层的 ``llm_stream`` 都写顶层；检索 / 摄取 / 评估
    各阶段写 ``details`` 子字典。汇总对两侧形态都兼容。
    """
    value = details.get(key)
    if value is not None:
        return value
    return item.get(key)


def _flat_token_usage_parts(token_usage: dict[str, Any]) -> tuple[int, dict[str, int]]:
    """平铺 ``token_usage`` 字典 → ``(calls, token 键)``。

    UsageAccumulator 形态以 ``calls`` 为准；缺 ``calls`` 但有 token 键（TUS2
    中间形态：归一 usage 字典，无计数键）按 ``calls=1`` 兜底，兼容已落盘数据。
    """
    tokens = _token_usage_tokens(token_usage)
    calls = token_int(token_usage.get("calls"))
    if calls is None:
        calls = 1 if tokens else 0
    return calls, tokens


def _token_usage_parts(token_usage: Any) -> tuple[int, dict[str, int]]:
    """读 ``token_usage`` 字典 → ``(calls, 归一 token 键)``，兼容三种形态。

    - 平铺 UsageAccumulator / 归一 usage 字典（见 :func:`_flat_token_usage_parts`）；
    - evaluation 嵌套形态（TUS4 实际写法）：``{"generation": ..., "judge": ...}``，
      各子字典为上述任一形态，两分量的 calls 与 token 键分别求和。
    """
    if not isinstance(token_usage, dict):
        return 0, {}
    if "calls" not in token_usage:
        subs = [
            token_usage[key]
            for key in ("generation", "judge")
            if isinstance(token_usage.get(key), dict)
        ]
        if subs:
            calls = 0
            tokens: dict[str, int] = {}
            for sub in subs:
                sub_calls, sub_tokens = _flat_token_usage_parts(sub)
                calls += sub_calls
                for token_key in _TOKEN_SUMMARY_KEYS:
                    value = sub_tokens.get(token_key)
                    if value is not None:
                        tokens[token_key] = tokens.get(token_key, 0) + value
            return calls, tokens
    return _flat_token_usage_parts(token_usage)


def _add_token_row(
    rows: dict[tuple[str, str | None, str], dict[str, Any]],
    stage: str,
    method: str | None,
    category: str,
    calls: int,
    tokens: dict[str, int],
) -> None:
    """同阶段 + 同 method + 同类别合并为一行（与 ``stage_timings`` 同构）。"""
    key = (stage, method, category)
    row = rows.get(key)
    if row is None:
        row = {"stage": stage, "method": method, "category": category, "calls": 0}
        rows[key] = row
    row["calls"] += calls
    for token_key in _TOKEN_SUMMARY_KEYS:
        value = tokens.get(token_key)
        if value is not None:
            row[token_key] = row.get(token_key, 0) + value


class TraceService:
    """读取 JSON Lines trace 日志，供 Ingestion / Query 追踪页使用。"""

    def __init__(
        self,
        traces_path: str | Path | None = None,
        *,
        settings: Settings | None = None,
    ) -> None:
        if traces_path is not None:
            self._path = resolve_log_path(traces_path)
        elif settings is not None:
            self._path = resolve_log_path(settings.observability.log_file)
        else:
            self._path = resolve_log_path(_DEFAULT_TRACES)
        self._cache_lock = threading.Lock()
        # 按文件缓存：键为 (mtime_ns, size)。目录模式下历史日文件不再变化，只有当天文件会失效。
        self._file_cache: dict[Path, tuple[tuple[int, int], list[dict[str, Any]]]] = {}

    @property
    def path(self) -> Path:
        return self._path

    def list_traces(self, trace_type: str | None = None) -> list[dict[str, Any]]:
        """按时间倒序返回 trace 列表（最新在前）。"""
        records = self._load()
        if trace_type:
            records = [item for item in records if item.get("trace_type") == trace_type]
        records.sort(key=lambda item: item.get("started_at") or "", reverse=True)
        return records

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        if not trace_id:
            return None
        for item in self._load():
            if item.get("trace_id") == trace_id:
                return item
        return None

    def latest(self, trace_type: str) -> dict[str, Any] | None:
        traces = self.list_traces(trace_type)
        return traces[0] if traces else None

    @staticmethod
    def trace_source(trace: dict[str, Any]) -> str:
        """trace 来源标签：取 ``metadata.routes``（``chat`` / ``agentic`` ...），缺省为 ``default``。"""
        routes = (trace.get("metadata") or {}).get("routes")
        return str(routes).strip() if isinstance(routes, str) and routes.strip() else SOURCE_DEFAULT

    def query_sources(self) -> list[str]:
        """筛选器可选来源：固定的 KNOWN_SOURCES + 日志里出现过的其它来源。"""
        seen = {self.trace_source(item) for item in self.list_traces("query")}
        return [*KNOWN_SOURCES, *sorted(seen - set(KNOWN_SOURCES))]

    def search_query_traces(self, keyword: str, source: str | None = None) -> list[dict[str, Any]]:
        """按关键词（query / trace_id）与可选来源筛选 query trace；``source`` 为空表示不筛选。"""
        needle = (keyword or "").strip().lower()
        traces = self.list_traces("query")
        if source:
            traces = [item for item in traces if self.trace_source(item) == source]
        if not needle:
            return traces
        matched: list[dict[str, Any]] = []
        for item in traces:
            metadata = item.get("metadata") or {}
            query = str(metadata.get("query") or "")
            if needle in query.lower() or needle in str(item.get("trace_id") or "").lower():
                matched.append(item)
        return matched

    def stage_timings(self, trace: dict[str, Any], stages: list[str] | None = None) -> list[dict[str, Any]]:
        """按指定阶段名提取耗时（同名阶段累加，用于瀑布图）。"""
        wanted = list(stages or [])
        totals: dict[str, float] = {name: 0.0 for name in wanted}
        extras: list[dict[str, Any]] = []
        for record in trace.get("stages") or []:
            name = str(record.get("stage") or "")
            elapsed = float(record.get("elapsed_ms") or (record.get("details") or {}).get("elapsed_ms") or 0.0)
            if wanted and name in totals:
                totals[name] += elapsed
            elif not wanted:
                extras.append({"stage": name, "elapsed_ms": elapsed, "method": record.get("method")})
        if wanted:
            return [{"stage": name, "elapsed_ms": totals[name]} for name in wanted]
        return extras

    def stage_tokens(self, record: dict[str, Any]) -> dict[str, Any] | None:
        """按类别汇总整条 trace 的 token 用量（TOKEN_USAGE_STATS_SPEC §3.4，D3）。

        只读完整记录的既有阶段（不迁移、不改写历史 JSONL），在详情路由
        截取前 200 个 stage 之前调用（28 号 D2 同口径）。每个来源键按
        「``details`` 子字典优先、阶段记录顶层兜底」读取——``record_stage`` 的
        kwargs 形态（Chat 引擎各阶段、``llm_stream``）写在顶层，``details=``
        形态（检索 / 摄取 / 评估）写在子字典。来源映射：

        - ``chat_generation`` / ``llm_stream`` / ``mode_routing`` → ``llm``（单次
          调用形态：``usage`` 归一 / ``token_usage`` / 回退 ``input_tokens``）
        - ``chat_history`` / ``chat_rewrite`` / ``rerank`` / ``evaluation`` /
          ``transform``（任意 method）→ ``llm``；``dense_retrieval`` /
          ``embedding`` → ``embedding``（读 ``token_usage`` 字典）
        - ``agentic_search`` / ``tree_search`` → ``sidecar_llm``（``llm_call_count``
          → ``calls``，``total_llm_tokens`` → ``total_tokens``）
        - ``hybrid`` → ``sidecar_llm``（仅 details 带有 TUF1 ``agentic_usage``
          子字典时：按 sidecar 原生键出一行，method 沿用阶段 method）

        同阶段 + 同 method + 同类别的多条记录合并为一行，行顺序按首次出现；
        ``totals`` 按类别小计（token 键只在实际累加到时出现）。扩展口径键
        （TUF2/D3：``cached_prompt_tokens`` / ``reasoning_tokens``）随各来源的
        归一 usage / ``token_usage`` 逐键累加，不计入 ``total_tokens``；没有
        扩展键时输出与基线逐字节一致。没有任何行时返回
        ``None``。同一 LLM 调用不会因同时出现 ``llm_stream`` 与
        ``chat_generation`` 被计两次（E4：trace 内已有带 ``usage`` 的
        ``chat_generation`` 时跳过全部 ``llm_stream``）。
        """
        stages = record.get("stages") or []
        # E4 预扫描与逐阶段读取同口径：usage 在 details 或阶段顶层都识别。
        has_generation_usage = any(
            str(item.get("stage") or "") == "chat_generation"
            and normalize_usage(_source_value(item, item.get("details") or {}, "usage")) is not None
            for item in stages
        )
        rows: dict[tuple[str, str | None, str], dict[str, Any]] = {}
        for item in stages:
            self._collect_token_row(item, rows, has_generation_usage)
        if not rows:
            return None
        totals: dict[str, dict[str, int]] = {}
        for row in rows.values():
            subtotal = totals.setdefault(row["category"], {"calls": 0})
            subtotal["calls"] += row["calls"]
            for token_key in _TOKEN_SUMMARY_KEYS:
                value = row.get(token_key)
                if value is not None:
                    subtotal[token_key] = subtotal.get(token_key, 0) + value
        return {"rows": list(rows.values()), "totals": totals}

    def _collect_token_row(
        self,
        item: dict[str, Any],
        rows: dict[tuple[str, str | None, str], dict[str, Any]],
        has_generation_usage: bool,
    ) -> None:
        """按 §3.4 来源映射把单条 stage 记录并入 ``rows``；无可用数据时不产生行。

        每个来源键都按「``details`` 子字典优先、阶段记录顶层兜底」读取（见
        :func:`_source_value`）；``token_usage`` 兼容平铺计数形态、无 ``calls``
        的归一 usage 字典（按 1 次调用兜底）与 evaluation 的
        ``generation`` / ``judge`` 嵌套形态（见 :func:`_token_usage_parts`）。
        """
        name = str(item.get("stage") or "")
        details = item.get("details") or {}
        method_value = item.get("method")
        method = str(method_value) if method_value else None
        if name == "chat_generation":
            usage = normalize_usage(_source_value(item, details, "usage"))
            if usage is not None:
                _add_token_row(rows, name, method, "llm", 1, dict(usage))
            return
        if name == "llm_stream":
            if has_generation_usage:
                return
            usage = normalize_usage(_source_value(item, details, "usage"))
            if usage is not None:
                _add_token_row(rows, name, method, "llm", 1, dict(usage))
            return
        if name == "mode_routing":
            calls, tokens = _token_usage_parts(_source_value(item, details, "token_usage"))
            if calls:
                _add_token_row(rows, name, method, "llm", calls, tokens)
            else:
                # 历史 trace 形态：只有 input_tokens（system-one 输入侧）。
                input_tokens = token_int(_source_value(item, details, "input_tokens"))
                if input_tokens is not None:
                    usage = normalize_usage({"input_tokens": input_tokens})
                    if usage is not None:
                        _add_token_row(rows, name, method, "llm", 1, dict(usage))
            return
        category = _TOKEN_USAGE_CATEGORIES.get(name)
        if category is not None or name == "transform":
            calls, tokens = _token_usage_parts(_source_value(item, details, "token_usage"))
            if calls:
                # D6：calls_with_usage == 0（调用了但 provider 全程未回 usage）照常出行，
                # token 键缺省——「调用了但无用量」在汇总中可见。
                _add_token_row(rows, name, method, category or "llm", calls, tokens)
            return
        if name in _SIDECAR_TOKEN_STAGES:
            calls = token_int(_source_value(item, details, "llm_call_count"))
            if calls:
                tokens: dict[str, int] = {}
                total = token_int(_source_value(item, details, "total_llm_tokens"))
                if total is not None:
                    tokens["total_tokens"] = total
                _add_token_row(rows, name, method, "sidecar_llm", calls, tokens)
            return
        if name == "hybrid":
            # TUF1：第三路触发且拿到响应时 details 里带 ``agentic_usage``
            # 子字典（sidecar 原生键）；未触发 / 降级 / 无响应时不写键，
            # 该阶段不产生行（与基线一致）。
            agentic_usage = _source_value(item, details, "agentic_usage")
            if isinstance(agentic_usage, dict):
                calls = token_int(agentic_usage.get("llm_call_count"))
                if calls:
                    tokens = {}
                    total = token_int(agentic_usage.get("total_llm_tokens"))
                    if total is not None:
                        tokens["total_tokens"] = total
                    _add_token_row(rows, name, method, "sidecar_llm", calls, tokens)

    def _trace_files(self) -> list[Path]:
        if is_single_file(self._path):
            return [self._path]
        if not self._path.is_dir():
            return []
        return sorted(self._path.glob(f"{TRACE_FILE_PREFIX}-*{TRACE_FILE_SUFFIX}"))

    def _load(self) -> list[dict[str, Any]]:
        """解析 trace 日志（单文件或按日目录）；逐文件以 (mtime_ns, size) 为键缓存。

        返回新列表（调用方可原地排序），其中的 trace dict 与缓存共享，调用方只读。
        """
        files = self._trace_files()
        records: list[dict[str, Any]] = []
        for path in files:
            records.extend(self._load_file(path))
        with self._cache_lock:
            for stale in set(self._file_cache) - set(files):
                del self._file_cache[stale]
        return records

    def _load_file(self, path: Path) -> list[dict[str, Any]]:
        try:
            stat = path.stat()
        except OSError:
            return []
        if not path.is_file():
            return []
        key = (stat.st_mtime_ns, stat.st_size)
        with self._cache_lock:
            cached = self._file_cache.get(path)
            if cached is not None and cached[0] == key:
                return cached[1]
        try:
            records = self._parse(path.read_text(encoding="utf-8"))
        except OSError:
            return []
        with self._cache_lock:
            self._file_cache[path] = (key, records)
        return records

    @staticmethod
    def _parse(text: str) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            # JSONFormatter 把 extra 合并到顶层；兼容 {message, extra} 两种形态。
            if "trace_id" not in payload and isinstance(payload.get("extra"), dict):
                payload = dict(payload["extra"])
            if payload.get("trace_id"):
                records.append(payload)
        return records
