"""PageIndex sidecar API 契约常量（PF4 单一所有者）。

``pi_adapter.py``（/status 的 ``version`` 字段）与 ``server.py``（FastAPI
``version=`` 元数据）都从这里导入；**PageIndex sidecar 范围内**（
``scripts/pageindex/``）``API_VERSION =`` 赋值仅此一处
（PAGEINDEX_FOLLOWUPS_SPEC §10.3）。仓库级其他 sidecar 各有独立契约
（如 ``scripts/ocr/server.py`` 自带 ``API_VERSION = "1.0"``），不在本
守卫范围。纯常量模块：主 venv 与 sidecar venv 都能导入，不触发
pageindex / litellm。
"""

API_VERSION = "1.0"
