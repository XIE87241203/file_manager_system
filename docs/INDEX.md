# 项目索引入口

用途：给后续维护者（包括 AI 助手）一个稳定的起点，先在这里定位模块与文档，再进入源码。代码规范以项目根目录的 [AGENTS.md](../AGENTS.md) 为唯一来源，本文不重复规范条款。

## 快速定位

| 要改什么 | 先看这里 | 核心文件 |
| --- | --- | --- |
| 启动、蓝图、权限拦截、500 脱敏 | [01-启动与架构](wiki/01-启动与架构.md) | `backend/main.py` |
| 建表、字段、版本迁移、索引 | [02-数据库与迁移](wiki/02-数据库与迁移.md) | `backend/db/db_constants.py`、`db_manager.py` |
| 扫描、索引、回收站、缩略图 | [03-文件索引与扫描生命周期](wiki/03-文件索引与扫描生命周期.md) | `backend/file_repository/scan_service.py` |
| 查重（MD5 / 文件名 / pHash / 视频指纹）、忽略清单、结果过滤 | [04-查重与忽略清单](wiki/04-查重与忽略清单.md) | `backend/file_repository/duplicate_check/duplicate_service.py`、`checker/video/utils/video_similarity_Tree.py` |
| 相册、人脸、人物、收藏 | [05-相册与人脸识别](wiki/05-相册与人脸识别.md) | `backend/album/` |
| 任务状态、暂停/恢复/停止 | [06-任务中心与异步任务](wiki/06-任务中心与异步任务.md) | `backend/common/base_async_service.py` |
| 前端页面、组件、请求封装 | [07-前端页面与组件约定](wiki/07-前端页面与组件约定.md) | `frontend/common/` |
| 文案 key、中英对齐 | [08-i18n与校验](wiki/08-i18n与校验.md) | `backend/i18n/`、`frontend/common/i18n/` |
| 部署、端口、日志、故障 | [09-运维部署与故障排查](wiki/09-运维部署与故障排查.md) | `Dockerfile`、`config.py` |
| 版本与更新日志 | [10-版本变更记录](wiki/10-版本变更记录.md) | `config.py`、`backend/system/` |
| 首页新手引导、引导弹窗顺序 | [11-新手引导](wiki/11-新手引导.md) | `backend/onboarding/`、`frontend/common/onboarding/` |
| 模块开关、首页分组显隐 | [12-模块开关与首页可见性](wiki/12-模块开关与首页可见性.md) | `backend/setting/setting_models.py`、`frontend/home/home.js`、`frontend/setting/setting.js` |
| 整理文件、保留子目录与空目录清理 | [13-文件整理与目录保留](wiki/13-文件整理与目录保留.md) | `backend/organize/organize_task_service.py`、`frontend/organize/organize_task.js` |

## 机器索引

位于 `docs/ai/`，由 `tools/gen_docs_index.py` 自动生成，请勿手工编辑：

- `project-map.json`：模块级索引，含职责、关键词、入口文件、关联 wiki。
- `file-index.json`：文件级索引，含顶层符号、路由、接口地址、引用的数据库表。
- `api-routes.md`：全部 API 路由表（路径、方法、处理函数、Token 装饰器、源码行号）。
- `check-report.md`：i18n 对齐、HTML/JS/CSS 配对、DB 迁移分支、wiki 过期校验结果。

生成与校验命令：

```bash
python tools/gen_docs_index.py          # 重新生成索引
python tools/gen_docs_index.py --check  # 校验索引是否过期；有 ERROR 时退出码为 1
```

## 维护约定

1. 新增模块或改动路由后，先运行 `python tools/gen_docs_index.py`，再提交索引变更。
2. `docs/BASELINE` 记录文档对应的源码基准提交；源码发生实质变化后，先更新它，再重新生成索引。
3. 修改某模块的设计或约定时，同步更新对应 wiki 页的正文和 front-matter 中的 `verified_commit`。
4. bump 数据库版本时必须同时改 `DBConstants.DB_VERSION` 并在 `db_manager.py` 增加 `old_version < N` 分支，否则校验会报 ERROR。
5. 新增文案 key 必须同时写入中英语言包，校验失败不得提交。
6. 接手任何任务的第一步：读本文 → 读对应 wiki 页 → 按机器索引定位文件。

## 数据来源说明

- 可信来源：`backend/`、`frontend/`、`config.py`、`requirements.txt`、`Dockerfile`、`AGENTS.md`、`README_zh.md`。
- 已废弃来源：`.qoder/repowiki/` 是旧工具生成的 wiki 缓存，基于旧提交 `c076ba5`，未纳入版本管理，且索引 `source_files` 为空。**后续维护不要读取、引用或据此改动代码**，以本文和 `docs/wiki/` 为准。
- 临时数据：`data/`、`experiments/` 不纳入文档索引。
