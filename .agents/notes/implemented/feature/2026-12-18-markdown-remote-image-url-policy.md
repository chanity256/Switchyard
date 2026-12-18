# Agent Note: Markdown URL 图片口径变更——由「不解析」到门控远程抓取

Status: implemented

## Problem

[2026-10-07 note](2026-10-07-markdown-loader-vault-root-no-cache.md) 明确否决了「URL 图片走本地下载后落盘」，理由是直接违反离线确定性测试纪律（摄取期零网络）；IR7.2 据此记「URL 图片不解析」偏差。该取舍的实际代价：上传 MD 里图片全为线上链接时图片内容完全不可检索（用户 2026-12-12 反馈的实际痛点）。

## Decision

MARKDOWN_REMOTE_IMAGE 规格（MRI 系列，冻结于 `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md`）正面化解了这一冲突，口径变更如下：

- **URL 图片从「不解析」改为「解析并门控抓取」**：`ingestion.markdown.remote_images.enabled: true` 时，MarkdownLoader 两趟处理——第 1 趟解析出全部图片目标，第 2 趟批量经 `RemoteImageFetcher` 抓取落盘；`fetcher=None`（代码缺省 / 配置关闭）时产物与基线**逐字节一致**，URL 原样保留。
- **离线确定性纪律不破例，而是分层**：单元 / 集成测试零网络不变（fetcher 全部 mock / `httpx.MockTransport` 注入）；真实网络只进环境变量门控测试（`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1`），生产摄取的网络行为由配置开关显式授权（D2 裁决仓库配置默认开启）。
- **安全边界随之外移**：抓取带 SSRF 基线（私网拒绝、重定向逐跳重校验、IP pinning 防 DNS rebinding、流式限额、魔数判型），替代「根本不发请求」这一最保守边界。
- **Vision 描述可注入正文**：`image_captioner.inject_into_text: true` 时描述以 `[图片描述: ...]` 进 chunk 正文，dense / BM25 均可检索；对本地图片与 PDF 内嵌图同样生效（MRI4）。

## Consequences

- 旧 note 的「URL 条款」自本 note 起失效（其头部已加取代标注）；其余条款（vault_root、loader 缓存、空文件、坏 frontmatter）不受影响。
- 摄取期在开关开启时存在网络外发（图床 GET + 可选 Vision 调用），隐私口径写入 USAGE_GUIDE 第 15 章与规格 §8。
- 实测收益（MRI7，2026-12-18）：MRI0 20 题图片内容类题集注入开 hit_rate@5 0.90 / MRR 0.7833 vs 注入关 0.70 / 0.5708——原「静默跳过」的图片内容从不可检索变为可检索且提升显著。

## Verification

- `fetcher=None` 基线不变：`tests/unit/test_markdown_loader.py` 既有 29 例全绿；URL 保留行为由新增回归用例锁定（旧 note 时代 29 例中无 `://` 用例、URL 行为未被测试锁定的缺口已补）。
- 门控真实冒烟与检索指标：`tests/e2e/test_markdown_remote_image_integration.py`（默认 skip），指标落盘冻结规格绑定分析 `docs/frozen/markdown-remote-image-mri0_frozen.md` §7。
