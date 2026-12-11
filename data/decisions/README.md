# 决策数据库 v0.1.3

现有十二个研究初稿（四批）。入口：[静态页面](../../docs/decisions/index.html) · [索引](index.json) · [Schema](schema.json) · [研究规范](../../methodology/decision-analysis.md)。

每个节点包含 decision.json（结构化事实、备选、来源）、analysis.md（研究稿）、sources.json（来源镜像）。新增案例须同步更新索引及静态页面。节点以固定 commit 锚定，避免行号随图谱更新漂移。未进行全量边检索，现阶段不代表完整史料校勘。JSON Schema 采用 Draft 2020-12。

本地预览：在仓库根目录运行 `python -m http.server 8000`，访问 `http://localhost:8000/docs/decisions/`。

数据校验：`python tests/test_decisions.py`。
