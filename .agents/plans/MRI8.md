# Plan: [MRI8] 回写与收口（docs 回写 + 验收勾稽 + 规格冻结）

Status: implemented

## Files

按改动顺序：

1. `docs/reference/USAGE_GUIDE.md`
   - §15「Markdown 远程图片缓存（MRI 系列）」扩写为完整章节「Markdown 远程图片与图片描述」：开关（`ingestion.markdown.remote_images.enabled`，D2 裁决默认 `true`，设回 `false` 即完全离线路径）、关键配置项（`image_captioner.enabled` / `inject_into_text` / `max_caption_chars` / `cache_dir` / `cache_ttl_days`）、`--force` 迁移（已有 `source_url`/`content_sha256` 扩列自动迁移）、缓存清理、回退方案（先本地化图片再摄取）、§8 隐私提示（URL 图片外发到图片主机 + Vision 描述外发）。
   - §9「安全边界（必读）」补外发条目：启用远程图片后摄取期存在网络外发（图片抓取 + Vision API），与既有「离线确定性测试」纪律的边界说明。
2. `.agents/notes/implemented/feature/2026-12-18-markdown-remote-image-url-policy.md`（新）
   - 记录 URL 图片口径变更：2026-10-07 note 否决「URL 图片本地下载落盘」（摄取期零网络）→ MARKDOWN_REMOTE_IMAGE 规格以「门控真实网络摄取 + 离线测试零网络（mock 注入）」正面化解；指向冻结后规格路径与 MRI7 实测指标（hit_rate 0.90 vs 0.70）。
3. `.agents/notes/implemented/feature/2026-10-07-markdown-loader-vault-root-no-cache.md`
   - 头部加一行：「URL 条款已由 MARKDOWN_REMOTE_IMAGE 规格取代（冻结后见 `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md`）」，正文不改。
4. `config/settings.yaml` — 核对即可：MRI5 已完成 `ingestion.markdown.remote_images` 与 `image_captioner.inject_into_text` 注释/取值（D2 裁决行已确认在位），预计 0 改动。
5. `README.md` 文档导航表 — 核对/更新（注意：该文件含用户未提交改动，只做最小 hunk 编辑，不整文件暂存）。
6. 冻结移动（`git mv`，保留历史）：
   - `docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` → `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md`（frozen/ 现有最大编号 31）
   - `docs/analysis/markdown-remote-image-mri0.md` → `docs/frozen/markdown-remote-image-mri0_frozen.md`（绑定型分析随规格冻结，不带编号）
   - 冻结文件头加冻结记录：冻结时间 + 完成概要 3–5 行（必含 MRI0–MRI8 收口与 MRI7 指标）。
7. 全仓引用同步（冻结后路径）：
   - 规格 MRI8 任务行回填「已完成」+ §6 验收清单 8 项勾选 + 版本记录追加
   - 规格内 `../analysis/markdown-remote-image-mri0.md` → frozen 路径
   - `docs/MOC.md`：specs/ 分区条目移到 frozen/（32 号）、analysis 分区移除 mri0 行、谱系表 MRI 行流转方式更新（注意：该文件含用户未提交改动，最小 hunk）
   - README 导航表指向 frozen 路径；其他文档引用全仓 grep 清零
8. `AGENTS.md`「开发文档参考」新增一行（冻结时才加）：改动 `src/libs/loader/markdown_loader.py` 图片链路、`src/ingestion/transform/image_captioner.py` 或 `ingestion.markdown` 配置前先读 `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md`。

## Order

1. 文档回写（1–5）：USAGE_GUIDE、新 agent note、旧 note 头部、settings 核对、README 核对。纯 docs 改动，先落内容。
2. 验收勾稽（§6 8 项）：逐项核对证据（各项均有既有测试/实测支撑：loader 29 例 + URL 回归、fetcher SSRF 单测、MRI7 门控实测、drift guard、红线），在冻结移动前完成，失败则先修。
3. 冻结移动与引用同步（6–7）：`git mv` → 冻结头 → 规格回填/勾选 → MOC/README/全仓引用。
4. AGENTS.md 条目（8）最后加，与冻结移动集中**同一次提交**（steering 文件改动触发付费 `agent-evals.yml` ~20min，只触发一次）。
5. 最终验证 + 按 D1 提交流程（fork 分支 + PR）。

## Risks

- **用户未提交改动**：`README.md` / `docs/MOC.md` / `.gitignore` / `docs/backlog/README.md` / `?? docs/backlog/retrieval-benchmark-webui_backlog.md` 全程不卷入提交。编辑 README/MOC 用最小 hunk；提交时按 `ea6ed28` 先例精确剥离所需行（`git apply --cached`）。
- **付费 evals**：AGENTS.md 改动触发 `agent-evals.yml`（~20min）。与冻结移动集中一次提交；PR 上需等该 job 通过。
- **引用漏改**：冻结移动后任何残留 `docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` 或 `docs/analysis/markdown-remote-image-mri0.md` 引用会被 drift guard（`tests/unit/test_docs_links.py`）拦截，属可测风险。
- **`sync_spec.py` 源路径变化**：冻结后规格源变 frozen 路径，需 `--force` 重同步 `references/`（mri-0X 文件），否则 skill 引用漂移。
- **Droid Auto Review 未出结果**：PR #76 的 review run 50217794037 仍在运行、零 findings。若结论晚到且有 P0/P1，另开修复轮处理，不阻塞本计划。
- **`.agents/notes/` 不受 MOC 约束**：新 note 无需 MOC 登记，但需符合 notes 目录既有命名（`YYYY-MM-DD-<slug>.md`）。

## Verification

- `python .factory/skills/auto-builder/scripts/sync_spec.py --spec docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md --prefix mri --force` 成功，references/ 同步无漂移。
- `pytest tests/unit/test_docs_links.py` 2 例全绿（MOC 登记 + 零坏链）。
- 禁网全量（CI 等价）：`NO_PROXY='*' python -m pytest tests -o addopts="" -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`，预期 **3994 passed / 38 skipped / 1 xfailed**（纯 docs 收口不新增测试；如有变化须逐项解释）。
- `python scripts/check_redlines.py` 0 违规。
- `grep -rn "docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC\|docs/analysis/markdown-remote-image-mri0" --include="*.md" .`（排除 .git）零残留。
- §6 验收 8 项逐项有证据引用后勾选；不接受无证据勾选。

## Deviations

- `config/settings.yaml` 实际改动 1 行（注释内规格路径更新为冻结路径），非计划预估的「0 改动」。
- MOC 冻结登记落点：specs/ 分区的 MRI 行删除，32 号规格与冻结分析两行登记进 frozen/ 分区索引表（对齐 30 号先例；31 号行此前留在 specs/ 表属既有历史状态，未动）。
- 冻结规格内 `../frozen/` 链接随移动改为同目录相对链接（计划未单列，属移动的必然结果）。
- 其余按计划执行；验证实测：drift guard 2/2 绿、红线 0 违规、禁网全量 3994 passed / 38 skipped / 1 xfailed（与预期一致）。
