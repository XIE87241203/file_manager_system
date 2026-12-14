# 项目代码规范 (Project Coding Standards)

本规范旨在为 `file_manager_system` 项目提供统一的代码编写与协作标准，确保代码的可读性、可维护性和安全性。

## 0. 全局规则 (Global Rules)
- **沟通语言**: 与 AI 的交互及所有回复统一使用 **中文**。
- **代码注释**: 所有方法（包括后端 API、业务函数、前端 JS 函数等）必须添加中文注解：
    - **用途说明**: 描述方法的具体功能。
    - **入参说明**: 详述参数来源、类型及含义（如 API 的 Query/Body 参数）。
    - **返回值说明**: 详述返回值的结构及关键字段（如果存在返回值）。
    - **同步更新**: 代码逻辑变更时，必须立即更新注释，确保 100% 一致。
- **回复准则**: 助手必须使用中文回复用户。
- **无损修改**: **约定改动代码时不要影响无关功能**。严禁改动与本次任务无关的现有代码逻辑、功能或格式。
- **类型声明**: **声明变量时必须显式标注变量类型**（例如 Python 中的 `count: int = 0`）。
- **数据结构**: **能用数据类（如 Python 中的 `dataclass`）尽量不要用字典（`dict`）**，以增强类型的可追溯性和代码健壮性。
- **日志规范**: **严禁使用 `print()`**。必须使用 `backend/common/log_utils.py` 中的 `LogUtils` 类（`info`, `debug`, `error`, `api`）。日志中的所有文案内容必须使用 `backend/common/i18n_utils.py` 的 `t` 方法进行适配。
- **内存敏感**: **严禁一次性读取全表数据到内存中**。涉及大量数据处理（如清理、导出、批量更新）时，必须采用分页查询或分批处理机制（Chunked Processing），单次处理量建议控制在 100-1000 条以内，以防 OOM。
- **身份验证**: 除登录接口外，所有前后端交互必须通过 Token 验证。Token 存储于浏览器 Cookie，后端通过 `AuthManager` 校验。
- **工具调用**: AI 在执行修改任务时，必须正确调用 IDE 提供的工具方法（如 `write_file`, `replace_text`）来确保代码修改的准确性。

## 0.1 项目文档与维护职责（强制）
- **先读文档**：接手任何任务的第一步是阅读 `docs/INDEX.md`，再按索引打开对应的 `docs/wiki/` 主题页，最后才进入源码；禁止仅凭搜索结果盲改。
- **机器索引只读**：`docs/ai/` 下的 JSON 与路由表由 `tools/gen_docs_index.py` 生成，禁止手工编辑。改动代码后必须运行 `python tools/gen_docs_index.py --check` 确认无 ERROR；涉及路由、模块职责或表结构变化时先运行不带参数的命令重新生成。
- **wiki 同步**：修改设计约定、查重/扫描/相册/任务等核心逻辑或数据库版本时，同步更新对应 wiki 页正文与 front-matter 中的 `verified_commit`，并在源码基准变化时更新 `docs/BASELINE`。
- **规范单一来源**：本文件是代码规范的唯一来源；新增约定写进本文件，不在 wiki 中重复规范条款，wiki 只记录设计意图、流程与坑点。
- **废弃来源**：`.qoder/repowiki/` 是基于旧提交 `c076ba5` 的未入库缓存，`source_files` 为空且内容过期；禁止读取、引用或据此改动代码。项目文档以 `docs/INDEX.md` 与 `docs/wiki/` 为准。
- **长期维护**：每次完成实质改动后都必须检查是否需要更新 wiki 与本规范，避免文档再次落后代码。

## 1. 目录结构与组织
- **`/backend`**: 后端逻辑（Python/Flask），按功能模块划分（如 `auth/`, `setting/`）。
- **`/frontend`**: 前端界面（HTML/JS/CSS）。
    - **文件配对**: **每个 HTML 文件必须有一个同名的 JS 文件 and CSS 文件**。如果不存在，则必须创建。
    - **位置一致**: 页面专用的 JS/CSS 与 HTML 必须在同一目录下。
- **公用代码**: 后端位于 `backend/common/`，前端位于 `frontend/common/`。
- **配置文件**: 根目录 `requirements.txt` (依赖)、`config.py` (全局静态配置)；`backend/setting/setting.json` (业务配置)。

## 2. 后端开发规范 (Python)
- **命名规范**:
    - 与数据库直接交换数据的 model 必须以 **`DBModel`** 结尾。
    - 用作 API 返回的数据类 must be defined with **`Result`** 结尾。
    - 其他通用数据对象默认使用 **`Info`** 结尾。
- **类型提示**: 所有方法 must be defined with 显式标注入参 and 返回值类型。
    - 示例：`def get_data(uid: str) -> dict:`
- **逻辑分层**: 
    - `main.py` 仅用于路由分发，禁止实现业务逻辑。
    - 业务逻辑必须封装在专用的业务类中（如 `FileService`），实现高内内聚低耦合。
- **代码风格**: 遵循 PEP 8 规范。
- **API 设计**: 
    - RESTful 风格，返回统一的 JSON 格式（包含 `status` 字段）及正确的 HTTP 状态码。
- **配置管理**: 在 `Setting` 类中新增变量时，必须同步修改 `save_config` 方法。
- **异常处理**: **所有捕获到的异常都要使用 LogUtils 打印出来**。
- **多语言适配 (i18n)**: 
    - **严禁硬编码**: 严禁在 Python 代码中直接硬编码文案、错误提示或日志描述。
    - **统一调用**: 必须使用 `from backend.common.i18n_utils import t` 并调用 `t('key', ...)` 获取文案。
    - **文件同步**: 所有新增的 Key 必须同步维护在 `backend/i18n/zh.py` (中文) 和 `backend/i18n/en.py` (英文) 中，确保 Key 一致、文案数目始终保持一致且一一对应。

## 3. 前端开发规范 (JS/HTML/CSS)
- **模块化模式 (Module Pattern)**: 严禁全局变量/函数。使用对象字面量组织代码：
    - `State`: 管理页面状态（分页、定时器等）。
    - `UIController`: DOM 缓存及渲染逻辑。
    - `API`: 封装异步请求（基于 `Request` 工具类）。
    - `App`: 入口，负责初始化与事件绑定。
- **文件引用**: HTML 必须正确引用同名的 JS 和 CSS 文件。
- **样式分离**: **所有 CSS 样式必须存放在对应的 `.css` 文件中**。严禁在 HTML 中编写内联样式（`style="..."`）或 `<style>` 标签块。
- **工具类使用**: 
    - 请求：必须使用 `frontend/common/request.js`。
    - 提示：必须使用 `Toast.show()`。
    - 进度：长时任务必须调用 `UIComponents.showProgressBar`。
    - **进度条冲突处理**: 当调用 `UIComponents.showProgressBar` 展示精细进度时，必须将 `Request` 方法中的 `showMask` 参数显式设置为 `false`，或直接不使用 `showProgressBar`。严禁两者同时开启。
- **顶部工具栏组件 (Header Toolbar)**:
    - **默认头部**: 必须使用 `frontend/common/header_toolbar/default/default_header_toolbar.js`。
    - **搜索头部**: 必须使用 `frontend/common/header_toolbar/search/search_header_toolbar.js`。
- **API 请求规范**:
    - **文件命名**: 所有 API 请求逻辑必须封装在与 JS 逻辑文件同名且以 **`_request.js`** 结尾的文件中（例如 `file_repository.js` 对应 `file_repository_request.js`）。
    - **接口形式**: 每个 API 方法 must provide **成功回调 (onSuccess)** and **错误回调 (onError)** 供页面逻辑处理状态。
- **UI 交互约定**: 
    - HTML的控件均使用 `id` 绑定 JS 逻辑，`class` 绑定 CSS 样式。
    - 批量删除列表：复选框位于最右侧，支持点击行自动选中。
    - 选中反馈：选中行必须应用 `.selected-row` 样式。
- **多语言适配 (i18n)**:
    - **严禁直接书写文案**: **前端文案禁止直接写在网页 HTML 中**。必须使用多语言标签（如 `data-i18n`）映射对应的文案 Key。
    - **JS 字符串**: 严禁在 JS 中硬编码提示字符串，必须通过多语言工具获取。
    - **显式标注**: HTML 元素必须使用 `data-i18n` (内容), `data-i18n-placeholder`, `data-i18n-title`, `data-i18n-value` 等属性显式标注。
    - **统一管理**: 必须使用 `frontend/common/i18n/i18n_utils.js` 进行初始化与渲染。
    - **文件同步**: 所有文案 Key 必须同步维护在 `frontend/common/i18n/zh.js` (中文) 和 `frontend/common/i18n/en.js` (英文) 中，确保 Key 一致、文案数目始终保持一致且一一对应。

## 4. 数据库说明
### 4.1 操作原则
- **物理删除**: 删除文件时同步清理 `file_index` 和 `duplicate_files`，禁止操作 `history_file_index`。
- **解耦**: `video_features` 和 `history_file_index` 与 `file_index` 无物理关联。
- **核心标识**: `history_file_index` 以文件内容为核心，`file_md5` 必须具备唯一性（UNIQUE），用于追溯仓库中曾出现过的唯一文件。

### 4.2 表结构摘要
- **`file_index`**: 当前有效文件索引（路径、MD5、缩略图等）。
- **`history_file_index`**: 历史记录，记录所有曾存在的文件及其删除时间。
- **`video_features`**: 视频指纹特征及属性。
- **`duplicate_groups` / `duplicate_files`**: 存储重复文件的分组标识与成员关联。
- **`ignored_filenames`**: 存储“忽略文件名”的数据，用于批量文件名查重。

## 5. 安全与配置规范
- **安全性**: 严禁明文存储密码，使用 SHA-256 哈希。防止路径穿越（如缩略图访问需校验基准路径）。
- **配置管理**: 全局静态配置统一存放在 `config.py` 的 `GlobalConfig` 类中。

---

# 助手设定 (Assistant Settings)

## 6.3 助手职责 (Professional Rules)
- **规范执行**: 严格遵守全局规则，遵循已有代码习惯，禁止改动与本次任务无关功能，包括但不限于中文注释（含用途、参数、返回值）、显式类型声明、严禁 print 滥用、异常必记日志以及正确调用 IDE 工具修改文件。
- **思维先行**: 先制定简单的流程，再执行操作。
