# EV4 实施计划：配置与 Web UI / CLI 双入口统一装配

任务：EVALUATION_RAGAS_SPEC §5 EV4（D1-a 开关 + 共享装配 + render_report 修复）。

## 复杂性判定

- 改 `config/settings.yaml` 结构（`evaluation.ragas` 嵌套节）→ 复杂。
- 跨 `core/settings` + `observability/evaluation` + `observability/dashboard/services` + `scripts` 四处。

## 文件清单与顺序

1. `src/core/settings.py`
   - 新增 `RagasEvaluationConfig`（`enabled: bool = False`，D1-a）；
   - `EvaluationConfig` 增 `ragas` 字段（default_factory）；
   - `_build_evaluation`：known 加 `"ragas"`，嵌套节按 `logging_sec` 同款解析
     （非 dict 忽略/报错、未知键经 `_extra` 收集、enabled 非布尔报 ConfigError）。
2. `src/observability/evaluation/assembly.py`（新增，装配单一来源）
   - `preflight_ragas(settings)`：`is_ragas_available()` + llm/embedding api_key
     未解析占位符检查 → 可读 `RuntimeError`（含 `pip install -e ".[eval]"` 提示）；
   - `build_ragas_judge(settings)`：LLMFactory/EmbeddingFactory 构造 + ragas_adapters 桥接；
   - `evaluator_for_backend(backend, settings)`：custom 原样；ragas → 预检 + Judge 装配的
     `RagasEvaluator`；composite → `ragas.enabled=false` 时**跳过 ragas 成员**（D1-a
     零 token 口径，杜绝误连默认 OpenAI judge），enabled=true 时仅向 ragas 成员传
     Judge 参数（`_custom_ctor` 忽略额外 kwargs）；
   - `build_default_runner(settings, evaluator)`：evaluator 含 `RagasEvaluator`
     （直接或 composite 成员）→ `EvalRunner(..., answer_generator=AnswerGenerator(LLMFactory.create(settings)))`；
     否则保持三参构造（`FakeEvalRunner` 3 参兼容）。
   - **monkeypatch 兼容**：`EvalRunner` / `HybridSearch` 经模块属性访问
     （`eval_runner_module.EvalRunner` / `hybrid_module.HybridSearch`），
     保 `test_evaluation_service.py::test_default_runner_factory_wires...` 绿。
3. `src/observability/dashboard/services/evaluation_service.py`
   - `evaluator_for_backend` 委托 assembly（保持导出名与 2 参 factory 签名）；
   - `_default_runner_factory` 委托 assembly `build_default_runner`。
4. `scripts/evaluate.py`
   - `build_runner`：同源委托 assembly（消除双入口分裂）；
   - `render_report`：`q.error` → `✗ error`；有 `hit_rate` → 既有 `✓ hit/✗ miss`；
     无 `hit_rate`（纯 ragas）→ `✓ ok` + 打印逐条有限指标。
5. `config/settings.yaml`：**不改**（用户有未提交改动；默认 false 在代码侧，
   文档回写归 EV6 USAGE_GUIDE）。

## 风险

- settings 结构变更破坏 `test_config_loading.py` 既有断言 → 新字段全默认值、
  未知键仍走 `extra`，既有用例应零感知；新增用例覆盖默认/显式/非法。
- composite 跳过 ragas 成员改变 `from_settings` 行为 → 仅当 ragas 在 backends 且
  enabled=false 时过滤；`test_composite_evaluator.py` 用显式注入 evaluator 构造，
  不经 from_settings 的过滤路径，应零感知（该文件另有 settings.yaml 已知失败 1 例）。
- 服务层纪律：assembly 位于 `observability/evaluation/`（非 dashboard services），
  惰性导入核心组件合法。

## 正确性证明

- 新增 `tests/unit/test_evaluation_assembly.py`（preflight 拦截 / ragas 装配 /
  composite 过滤 / runner 判定，全程 stub 零网络）；
- `tests/unit/test_config_loading.py`、`test_evaluation_service.py`、
  `test_evaluate_entry.py` 扩展用例全绿；
- `scripts/check_redlines.py` 0 违规；docs guards 绿。
