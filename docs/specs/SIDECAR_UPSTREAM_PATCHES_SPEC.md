<!-- 起源：42 号 PAGEINDEX_SIDECAR_FOLLOWUPS 规格（已冻结）冻结条款——§10.2 未关闭的上游记录类条目随冻结转入本台账跟踪（D6 裁决）。本台账只做跟踪与记录，不代为向任何上游提交 issue / 评论；是否对外提交由用户逐次指示。 -->

# PageIndex sidecar 上游跟踪台账 (pageindex-sidecar-upstream-tracking)

> 起源：[42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md](../frozen/42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md) 冻结记录（2026-12-22）——冻结时未关闭的 §10.2 条目按 D6 转入本台账
>
> 日期：2026-12-22（建档）
>
> 台账三问：① 解决什么——sirchmunk / pageindex 上游状态无人跟踪会导致生产限制（PDF 证据为空）与补丁丢失风险失去关闭路径（42 号 §1.3 第 1 问第 ④ 点）；② 更简方案——无：原跟踪方（SB 后续台账）已冻结，43 号前无其他活跃载体，纯文档跟踪是最小动作；③ 如何确认有效——跟踪表每条有核对日期与关闭条件，关闭时逐条销项；生产检出同步后 22 号 MS 探活描述失效点在本表记录。

## 跟踪表

| 条目 | 上游 | 状态（核对日期） | 本项目侧影响 | 关闭条件 |
|------|------|------------------|--------------|----------|
| DEEP 模式 PDF 证据链修复 | PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) | OPEN，0 条 review（2026-12-22，自 42 号 §10.2 接手） | 生产 `:8584`（`b314e11`）上 agentic_deep 对 PDF 证据仍为空 | 上游合入，且生产检出与 `.venv-sirchmunk` 同步到含该提交的版本 |
| 空 RRF 时 `ConfidenceDecision` 缺参 | PR [modelscope/sirchmunk#188](https://github.com/modelscope/sirchmunk/pull/188) | OPEN（2026-12-22）；本机靠未提交的 `retrieve/confidence.py` 补丁运行 | 补丁丢失时 DEEP 低置信路径返回 500（42 号 §9 R4） | 上游合入且生产检出同步；**同步前不得丢弃本机补丁**（上游含 #188 或等价修复后才可撤销） |
| pageindex DocStore 不按内容去重 | 未提交（草稿见 33 号 §2.3；`0.8.13` 仍不去重，PSF4 已核对） | 草稿保留（2026-12-22）；是否提交由用户逐次指示 | PSF2 交付后本项目侧已不依赖上游去重（映射层复用闭环） | 用户决定提交则跟踪 PR；决定不提交则销项 |
| sirchmunk 生产检出同步（随 #188 / #189） | 本机 `~/Desktop/Project/Job-Search/sirchmunk` `b314e11` | 待同步（2026-12-22 登记） | 同步后：401→500 现象消失（22 号 MS 探活说明中「Sirchmunk 把 401 包装成 500」描述届时失效，按 42 号 §7 只在台账记时点）；若上游届时未含 #188，先保补丁再同步 | 生产检出与 `.venv-sirchmunk` 同步完成并在本表记时点 |

## 已闭环（存档）

| 条目 | 结论 | 依据 |
|------|------|------|
| auth middleware 把 401 包装成 500（草稿） | 草稿关闭，不提交（上游 `main` 已修复） | 42 号 §10.2 第 3 行（2026-12-22 核对） |
