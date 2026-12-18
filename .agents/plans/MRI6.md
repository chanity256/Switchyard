# Plan: [MRI6] image_index 索引扩列（source_url / content_sha256 可空列）

Status: implemented

## Files
1. `src/ingestion/storage/image_storage.py` — 表结构 + 幂等迁移 + `ImageRecord` 扩字段 + `put`/`get`/`list_images` 兼容
2. `src/ingestion/pipeline.py` — store 阶段从 `ImageRef.position` 透传 `source_url`，按落盘字节计算 `content_sha256`
3. `src/api/schemas/images.py` — `ImageInfo` 追加两个可选字段（additive，pydantic 显式接收）
4. `tests/unit/test_image_index_expansion.py` — 新建测试（不动既有测试文件）
5. `docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` — D4 裁决回填 + MRI6 状态（persist 阶段）

## Order
1. storage：`_SCHEMA` 新库直含两列；`_migrate_columns()` 用 `PRAGMA table_info` 检测缺失列后 `ALTER TABLE ... ADD COLUMN`（幂等，旧库平滑升级）。`ImageRecord` 增 `source_url` / `content_sha256`（缺省 None，`to_dict` / `from_row` 双路径兼容，位置元组按列序 6/7 追加）。`put` 增同名 keyword-only 可选参数（str 或 None 校验），INSERT 扩为 8 列。`get` / `list_images` SELECT 列表补齐。
2. pipeline：`_persist_images` 内 `source_url = (ref.position or {}).get("source_url")`、`content_sha256 = hashlib.sha256(data).hexdigest()`（对本地/远程图片统一计算，NULL 仅出现在直接调 `put` 的旧调用方）。
3. api schema：`ImageInfo` 补可选字段，避免 pydantic 静默丢弃。
4. 测试 + spec 回填。

## Risks
- 旧库迁移：`ALTER TABLE ADD COLUMN` 对已有行自动填 NULL，满足「旧行为 NULL」；迁移失败则构造抛错（fail-fast，同现有建表语义）。
- `from_row` 位置元组路径：SELECT 列序必须与位置映射同步更新，全部 SELECT 统一 8 列结尾。
- `INSERT OR REPLACE`：不带新参数的重复 put 会把旧行的 source_url 覆写为 NULL——与幂等覆盖语义一致，在 docstring 说明。
- API/WebUI：`ImageInfo` 为 additive 可选字段，`DocumentDetail.images` 直用 dict 不受影响。
- 不改 `ImageRef` 六字段契约（spec Out of Scope）。

## Verification
- 新增 `tests/unit/test_image_index_expansion.py`：新库含列、put/get/list 往返、缺省 None、旧 6 列库迁移后旧行 NULL 且数据完好、重复打开迁移幂等、`ImageInfo` 接收新键、pipeline 透传（fake loader 带 `position.source_url` → 索引行可查）。
- 既有 `tests/unit/test_image_storage.py`、`test_ingestion_pipeline.py`、images 路由相关测试语义不变。
- CI 等价禁网全量（`NO_PROXY='*' python -m pytest tests -o addopts="" -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`）全绿；`python scripts/check_redlines.py` 0 违规。

## Deviations
- 无方案级偏离。实现轮次记录：Fix-Rounds 2——第 1 轮 `ImageRecord.from_row` 的 `return cls(...)` 漏传新字段（INSERT 落库正确、读回为 NULL，由 round-trip 测试捕获）；第 2 轮新测试自身 bug（`test_migration_idempotent_on_reopen` 在 `storage.close()` 后误调 `get()`），经用户授权移除 fix_mode 后修正测试（实现层当时 85/86 绿）。
- `content_sha256` 对本地图片同样计算（计划内「统一计算」口径，NULL 仅出现在未传参的直接 `put` 调用方）。
