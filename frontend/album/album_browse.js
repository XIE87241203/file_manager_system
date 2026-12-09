/**
 * 用途说明：相册浏览页面逻辑，负责按时间/文件名/文件大小全局排序与瀑布流渲染、动态时间轴/字母尺导航、搜索、
 * 无限滚动、按需生成缩略图、单项/批量下载与删除（移入回收站），以及媒体预览弹窗（图片/视频切换、下载、删除）。
 * 人物、猫与未检出相册复用同一列表与标尺；人物相册支持逐脸纠错，猫和未检出相册支持整张照片分类纠错。
 * 模块划分：State（状态）、UIController（DOM 与渲染）、API（接口封装）、App（入口与事件绑定）。
 */

/**
 * 用途说明：描述照片级分类纠错弹窗的完整状态。
 * 属性说明：filePath 为当前照片路径；item 为当前媒体项；category/personId/displayName 为后端当前分类；
 *           selectedCategory/selectedPersonId 为用户待保存选择；people/afterId/total/hasMore 管理人物下拉分页；
 *           requestToken 用于丢弃关闭弹窗后的过期响应。
 * @typedef {Object} PhotoCorrectionState
 * @property {string} filePath
 * @property {Object|null} item
 * @property {string} category
 * @property {number} personId
 * @property {string} displayName
 * @property {string} selectedCategory
 * @property {number} selectedPersonId
 * @property {Array<Object>} people
 * @property {number} afterId
 * @property {number} total
 * @property {boolean} hasMore
 * @property {string} errorMessage
 * @property {boolean} loading
 * @property {boolean} loadingMore
 * @property {boolean} saving
 * @property {number} requestToken
 */

/**
 * 用途说明：描述批量照片分类纠错弹窗的完整状态。
 * 属性说明：paths 为待纠错照片路径；selectedCategory/selectedPersonId 为用户待保存选择；
 *           people/afterId/total/hasMore 管理人物下拉分页；requestToken 用于丢弃关闭弹窗后的过期响应。
 * @typedef {Object} BatchCorrectionState
 * @property {Array<string>} paths
 * @property {string} selectedCategory
 * @property {number} selectedPersonId
 * @property {Array<Object>} people
 * @property {number} afterId
 * @property {number} total
 * @property {boolean} hasMore
 * @property {string} errorMessage
 * @property {boolean} loading
 * @property {boolean} loadingMore
 * @property {boolean} saving
 * @property {number} requestToken
 */

// --- 状态管理 ---
const State = {
    pageSize: 50, // 每页加载数量：50～500，步长 10，仅在后续分页请求时生效
    cursorPath: '', // 下一页游标：已加载列表中最后一条媒体路径，空字符串表示首批数据
    hasPrevious: false, // 是否还可以按当前已加载第一条路径继续向上加载
    loadDirection: '', // 当前请求方向：'' 空闲 / next 下一页 / previous 上一页 / anchor 锚点定位
    search: '',
    fileTypes: new Set(['image', 'video']), // 媒体类型多选：默认同时显示图片和视频，空集合表示不返回任何媒体
    userCategoryId: 0, // 相册用户分类筛选：0 表示全部，其他值为分类主键
    favoriteOnly: false, // 是否仅显示当前用户已收藏的媒体
    userCategories: [], // 当前仓库的相册用户分类列表 [{id, name, photo_count}]
    canManageCategories: false, // 当前用户是否可新增、重命名或删除分类（系统管理员或仓库管理员）
    columnCount: 'auto', // 显示列数：auto 按屏幕宽度自适应 / '1'～'10' 固定列数
    sidebarVisible: false, // 标尺侧边栏默认关闭；文件大小排序时保留设置区并自动展开
    sidebarWidthPercent: 40, // 标尺侧边栏宽度占布局宽度的百分比，范围30～80
    sidebarResizing: false, // 是否正在拖动标尺侧边栏边缘
    sidebarDragStartX: 0, // 拖动开始时的鼠标横坐标
    sidebarDragStartPercent: 40, // 拖动开始时的侧边栏宽度百分比
    sidebarDragLayoutWidth: 0, // 拖动开始时布局的像素宽度，用于计算拖动比例
    sortBy: 'album_time', // album_time 时间倒序 / file_name 文件名升序 / file_size 文件大小倒序
    orderAsc: false,
    items: [],
    total: 0,
    loading: false,
    hasMore: true,
    selected: new Set(), // 已选中的文件路径集合
    cardMap: new Map(), // file_path -> { card, item, img, placeholder, placeholderText, groupKey }
    groupMap: new Map(), // 当前排序分组键 -> { key, title, count }
    groupKeys: [], // 分组键列表，严格保持数据库全局排序顺序
    timelineTicks: [], // 动态标尺刻度缓存：[{ el, level, key, year, month, path, disabled }]
    axis: {
        letters: '#ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split(''), // 固定完整字母尺，# 置顶，无数据字母由后端结果置灰
        initialItems: [], // 文件名排序时的实际首字母分组
        yearItems: [], // 时间排序时的年份与未知日期分组
        expandedYear: '', // 当前展开的年份键，空字符串表示全部收起
        monthItems: [], // 当前展开年份下的月份分组
        expandedMonth: '', // 当前展开的月份键，空字符串表示全部收起
        dayItems: [], // 当前展开月份下的日期分组
        loadingLevel: '', // 正在请求的轴层级：year/month/day/initial
        requestToken: 0 // 轴请求代次，快速切换年份时丢弃过期结果
    },
    activeGroupKey: '', // 当前滚动位置对应的分组键
    previewIndex: -1, // 当前预览索引，-1 表示未打开
    queryToken: 0, // 请求代次，用于丢弃搜索切换后的过期响应
    scanInterval: null, // 索引扫描或缺失信息补全的进度轮询定时器，null 表示当前未运行
    scanTaskType: '', // 当前任务类型：scan 表示建立索引，metadata 表示补全缺少信息
    repoPermission: '', // 当前仓库权限：admin/member，成员仅可浏览
    personId: 0, // 当前人物相册的人物 ID，0 表示全部媒体
    personName: '', // 当前人物显示名称，用于人物上下文与纠错提示
    category: '', // 当前照片分类：'' 全部 / 'cat' 猫分类
    categoryName: '', // 当前分类显示名称，未传时使用本地化默认名称
    correction: {
        filePath: '', // 当前正在纠错的照片完整路径
        requestToken: 0, // 请求代次，关闭或切换照片后丢弃旧响应
        faces: [], // 当前照片的人脸列表
        people: [], // 已加载的可选人物列表
        afterId: 0, // 人物选项下一批游标
        total: 0, // 人物选项总数
        hasMore: true, // 是否还有未加载的人物选项
        errorMessage: '', // 首次加载失败文案，重试后清空
        dirtyFaces: new Set(), // 已修改归属但尚未保存的人脸 ID
        selectedTargets: new Map(), // 人脸 ID -> 用户下拉选择的目标人物 ID
        loading: false, // 是否正在加载照片人脸或首批人物
        loadingMore: false, // 是否正在加载更多人物选项
        saving: false // 是否正在提交纠错，防止重复保存
    },
    /** @type {PhotoCorrectionState} */
    photoCorrection: {
        filePath: '',
        item: null,
        category: 'auto',
        personId: 0,
        displayName: '',
        selectedCategory: 'auto',
        selectedPersonId: 0,
        people: [],
        afterId: 0,
        total: 0,
        hasMore: true,
        errorMessage: '',
        loading: false,
        loadingMore: false,
        saving: false,
        requestToken: 0
    },
    /** @type {BatchCorrectionState} */
    batchCorrection: {
        paths: [], // 待批量纠错的照片路径
        selectedCategory: 'auto', // 批量纠错目标分类
        selectedPersonId: 0, // 人物分类的目标人物 ID
        people: [], // 已加载的可选人物列表
        afterId: 0, // 人物选项下一批游标
        total: 0, // 人物选项总数
        hasMore: true, // 是否还有未加载的人物选项
        errorMessage: '', // 人物选项加载失败文案
        loading: false, // 是否正在加载首批人物
        loadingMore: false, // 是否正在加载更多人物选项
        saving: false, // 是否正在提交批量纠错
        requestToken: 0 // 请求代次，关闭弹窗后丢弃旧响应
    },
    // 相册分类弹窗状态：paths 为待设置分类的媒体路径，selectedId 为待保存分类主键（0 表示移出分类）
    categoryAssign: {
        paths: [],
        selectedId: 0,
        loading: false,
        saving: false,
        errorMessage: '',
        requestToken: 0
    },
    favoriteBusy: new Set(), // 正在提交收藏状态的媒体路径，防止重复点击
    sentinelObserver: null,
    topSentinelObserver: null,
    cardObserver: null,
    sidebarSizeObserver: null
};

// --- API 封装 ---
const API = {
    /**
     * 用途说明：获取当前用户在当前仓库中的权限。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCurrentUser(onSuccess, onError) {
        AlbumBrowseRequest.getCurrentUser(onSuccess, onError);
    },

    /**
     * 用途说明：按最后一条媒体路径拉取后续一页相册数据。
     * 入参说明：cursorPath (string) - 游标路径，空字符串表示第一页；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    fetchList(cursorPath, onSuccess, onError) {
        this.fetchListByCursor({ last_path: cursorPath || '' }, onSuccess, onError);
    },

    /**
     * 用途说明：按指定游标方向拉取相册数据，供下一页、上一页与锚点定位共用。
     * 入参说明：params (Object) - last_path/anchor_path/before_path 游标参数；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    fetchListByCursor(params, onSuccess, onError) {
        AlbumBrowseRequest.list({
            last_path: params.last_path || '',
            anchor_path: params.anchor_path || '',
            before_path: params.before_path || '',
            limit: State.pageSize,
            search: State.search,
            file_types: Array.from(State.fileTypes),
            sort_by: State.sortBy,
            order_asc: State.orderAsc,
            person_id: State.personId || '',
            category: State.category,
            user_category_id: State.userCategoryId,
            favorite_only: State.favoriteOnly
        }, onSuccess, onError);
    },

    /**
     * 用途说明：获取当前排序与筛选条件下的相册轴数据。
     * 入参说明：params (Object) - level/year/month 轴参数；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    fetchAxis(params, onSuccess, onError) {
        AlbumBrowseRequest.axis({
            level: params.level,
            year: params.year || '',
            month: params.month || 0,
            search: State.search,
            file_types: Array.from(State.fileTypes),
            sort_by: State.sortBy,
            order_asc: State.orderAsc,
            person_id: State.personId || '',
            category: State.category,
            user_category_id: State.userCategoryId,
            favorite_only: State.favoriteOnly
        }, onSuccess, onError);
    },

    /**
     * 用途说明：将文件移入回收站。
     * 入参说明：filePaths (Array<string>) - 文件路径列表；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    deleteFiles(filePaths, onSuccess, onError) {
        AlbumBrowseRequest.moveToRecycleBin(filePaths, onSuccess, onError);
    },

    /**
     * 用途说明：启动索引扫描任务。
     * 入参说明：fullScan (boolean) - 是否全量扫描；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    startScan(fullScan, onSuccess, onError) {
        AlbumBrowseRequest.startScan(fullScan, onSuccess, onError);
    },

    /**
     * 用途说明：启动缺失媒体信息补全任务。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    refreshMetadata(onSuccess, onError) {
        AlbumBrowseRequest.refreshMetadata(onSuccess, onError);
    },

    /**
     * 用途说明：停止索引扫描任务。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    stopScan(onSuccess, onError) {
        AlbumBrowseRequest.stopScan(onSuccess, onError);
    },

    /**
     * 用途说明：获取索引扫描进度。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getScanProgress(onSuccess, onError) {
        AlbumBrowseRequest.getProgress(onSuccess, onError);
    },

    /**
     * 用途说明：获取照片中的全部人脸及当前归属人物。
     * 入参说明：filePath (string) - 照片完整路径；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getFileFaces(filePath, onSuccess, onError) {
        PhotoCategoriesRequest.getFileFaces(filePath, onSuccess, onError);
    },

    /**
     * 用途说明：获取照片级分类纠错信息，包含自动分类、人物归属与可选人物列表。
     * 入参说明：filePath (string) - 照片完整路径；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getPhotoFileFaces(filePath, onSuccess, onError) {
        AlbumBrowseRequest.getPhotoFileFaces(filePath, onSuccess, onError);
    },

    /**
     * 用途说明：提交照片级分类纠错，人物分类必须同时提供目标人物 ID。
     * 入参说明：payload (Object) - 分类纠错参数；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    correctPhotoCategory(payload, onSuccess, onError) {
        AlbumBrowseRequest.correctPhotoCategory(payload, onSuccess, onError);
    },

    /**
     * 用途说明：批量提交多张照片的分类纠错，人物分类必须同时提供目标人物 ID。
     * 入参说明：payload (Object) - 批量分类纠错参数；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    correctPhotoCategoryBatch(payload, onSuccess, onError) {
        AlbumBrowseRequest.correctPhotoCategoryBatch(payload, onSuccess, onError);
    },

    /**
     * 用途说明：加载纠错弹窗可选人物，按 ID 分批获取。
     * 入参说明：afterId (number) - 人物游标；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    listPeople(afterId, onSuccess, onError) {
        PhotoCategoriesRequest.listPeople(afterId, 100, onSuccess, onError);
    },

    /**
     * 用途说明：提交单个人脸的人物归属纠错。
     * 入参说明：faceId (number) - 人脸 ID；personId (number) - 目标人物 ID；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    correctFace(faceId, personId, onSuccess, onError) {
        PhotoCategoriesRequest.correctFace(faceId, personId, onSuccess, onError);
    },

    /**
     * 用途说明：获取当前仓库的相册用户分类列表。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    listUserCategories(onSuccess, onError) {
        AlbumBrowseRequest.listUserCategories(onSuccess, onError);
    },

    /**
     * 用途说明：新增相册用户分类，成功后刷新分类列表与分类弹窗。
     * 入参说明：name (string) - 分类名称；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    createUserCategory(name, onSuccess, onError) {
        AlbumBrowseRequest.createUserCategory(name, onSuccess, onError);
    },

    /**
     * 用途说明：为选中的媒体设置唯一用户分类，0 表示移出分类。
     * 入参说明：filePaths (Array<string>) - 媒体路径；categoryId (number) - 分类主键；
     *           onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    assignUserCategory(filePaths, categoryId, onSuccess, onError) {
        AlbumBrowseRequest.assignUserCategory(filePaths, categoryId, onSuccess, onError);
    },

    /**
     * 用途说明：收藏或取消收藏当前用户的一张媒体。
     * 入参说明：filePath (string) - 媒体路径；favorite (boolean) - 是否收藏；
     *           onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    toggleFavorite(filePath, favorite, onSuccess, onError) {
        AlbumBrowseRequest.toggleFavorite(filePath, favorite, onSuccess, onError);
    }
};

// --- UI 控制模块 ---
const UIController = {
    elements: {},

    /**
     * 用途说明：初始化页面 UI、顶部工具栏、滚动监听与预览事件。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        I18nManager.init();
        I18nManager.render();

        SearchHeaderToolbar.init({
            searchHint: I18nManager.t('album.search_placeholder'),
            searchCallback: (content) => App.handleSearch(content),
            backCallback: () => {
                if (State.category) window.location.href = 'photo_categories.html';
                else if (State.personId > 0) window.location.href = 'photo_categories.html?view=people';
                else window.history.back();
            },
            menuCallback: (e) => this.showMenu(e)
        });

        // 顶部栏生成后挂载统一当前任务入口
        CurrentTasksApp.start();

        this.elements = {
            pageContent: document.getElementById('album-page-content'),
            personBar: document.getElementById('album-person-bar'),
            personBack: document.getElementById('album-person-back'),
            personName: document.getElementById('album-person-name'),
            timelineTicks: document.getElementById('album-timeline-ticks'),
            layout: document.getElementById('album-layout'),
            timeline: document.getElementById('album-timeline'),
            list: document.getElementById('album-list'),
            sidebarToggle: document.getElementById('album-sidebar-toggle'),
            sidebarResize: document.getElementById('album-sidebar-resize'),
            axis: document.getElementById('album-axis'),
            axisTitle: document.getElementById('album-axis-title'),
            sortFilter: document.getElementById('album-sort-filter'),
            typeFilter: document.getElementById('album-type-filter'),
            typeImageCheckbox: document.getElementById('album-type-image'),
            typeVideoCheckbox: document.getElementById('album-type-video'),
            categoryFilter: document.getElementById('album-category-filter'),
            favoriteFilter: document.getElementById('album-favorite-filter'),
            pageSizeFilter: document.getElementById('album-page-size-filter'),
            columnFilter: document.getElementById('album-column-filter'),
            totalCount: document.getElementById('album-total-count'),
            waterfall: document.getElementById('album-waterfall'),
            topSentinel: document.getElementById('album-top-sentinel'),
            loadPrevious: document.getElementById('album-load-previous'),
            loadingPlaceholder: document.getElementById('album-loading-placeholder'),
            loadMore: document.getElementById('album-load-more'),
            empty: document.getElementById('album-empty'),
            sentinel: document.getElementById('album-sentinel'),
            endTip: document.getElementById('album-end-tip'),
            selectionBar: document.getElementById('album-selection-bar'),
            selectedCount: document.getElementById('album-selected-count'),
            downloadSelectedBtn: document.getElementById('btn-download-selected'),
            categorySelectedBtn: document.getElementById('btn-category-selected'),
            deleteSelectedBtn: document.getElementById('btn-delete-selected'),
            cancelSelectionBtn: document.getElementById('btn-cancel-selection'),
            correctSelectedBtn: document.getElementById('btn-correct-selected'),
            correctionMask: document.getElementById('album-correction-mask'),
            correctionFileName: document.getElementById('album-correction-file-name'),
            correctionClose: document.getElementById('album-correction-close'),
            correctionLoading: document.getElementById('album-correction-loading'),
            correctionEmpty: document.getElementById('album-correction-empty'),
            correctionError: document.getElementById('album-correction-error'),
            correctionErrorText: document.getElementById('album-correction-error-text'),
            correctionRetry: document.getElementById('album-correction-retry'),
            correctionList: document.getElementById('album-correction-list'),
            correctionMore: document.getElementById('album-correction-more'),
            correctionMoreBtn: document.getElementById('album-correction-more-btn'),
            correctionCancel: document.getElementById('album-correction-cancel'),
            correctionSave: document.getElementById('album-correction-save'),
            photoCorrectionMask: document.getElementById('album-photo-correction-mask'),
            photoCorrectionFileName: document.getElementById('album-photo-correction-file-name'),
            photoCorrectionPreview: document.getElementById('album-photo-correction-preview-image'),
            photoCorrectionCurrent: document.getElementById('album-photo-correction-current'),
            photoCorrectionClose: document.getElementById('album-photo-correction-close'),
            photoCorrectionLoading: document.getElementById('album-photo-correction-loading'),
            photoCorrectionError: document.getElementById('album-photo-correction-error'),
            photoCorrectionErrorText: document.getElementById('album-photo-correction-error-text'),
            photoCorrectionRetry: document.getElementById('album-photo-correction-retry'),
            photoCorrectionForm: document.getElementById('album-photo-correction-form'),
            photoCorrectionCategory: document.getElementById('album-photo-correction-category'),
            photoCorrectionPersonGroup: document.getElementById('album-photo-correction-person-group'),
            photoCorrectionPerson: document.getElementById('album-photo-correction-person'),
            photoCorrectionMore: document.getElementById('album-photo-correction-more'),
            photoCorrectionMoreBtn: document.getElementById('album-photo-correction-more-btn'),
            photoCorrectionCancel: document.getElementById('album-photo-correction-cancel'),
            photoCorrectionSave: document.getElementById('album-photo-correction-save'),
            batchCorrectionMask: document.getElementById('album-batch-correction-mask'),
            batchCorrectionCount: document.getElementById('album-batch-correction-count'),
            batchCorrectionClose: document.getElementById('album-batch-correction-close'),
            batchCorrectionLoading: document.getElementById('album-batch-correction-loading'),
            batchCorrectionError: document.getElementById('album-batch-correction-error'),
            batchCorrectionErrorText: document.getElementById('album-batch-correction-error-text'),
            batchCorrectionRetry: document.getElementById('album-batch-correction-retry'),
            batchCorrectionForm: document.getElementById('album-batch-correction-form'),
            batchCorrectionCategory: document.getElementById('album-batch-correction-category'),
            batchCorrectionPersonGroup: document.getElementById('album-batch-correction-person-group'),
            batchCorrectionPerson: document.getElementById('album-batch-correction-person'),
            batchCorrectionMore: document.getElementById('album-batch-correction-more'),
            batchCorrectionMoreBtn: document.getElementById('album-batch-correction-more-btn'),
            batchCorrectionCancel: document.getElementById('album-batch-correction-cancel'),
            batchCorrectionSave: document.getElementById('album-batch-correction-save'),
            categoryMask: document.getElementById('album-category-mask'),
            categoryCount: document.getElementById('album-category-count'),
            categoryClose: document.getElementById('album-category-close'),
            categoryLoading: document.getElementById('album-category-loading'),
            categoryError: document.getElementById('album-category-error'),
            categoryErrorText: document.getElementById('album-category-error-text'),
            categoryRetry: document.getElementById('album-category-retry'),
            categoryList: document.getElementById('album-category-list'),
            categoryCreate: document.getElementById('album-category-create'),
            categoryNameInput: document.getElementById('album-category-name'),
            categoryAddBtn: document.getElementById('album-category-add'),
            categoryCancel: document.getElementById('album-category-cancel'),
            categorySave: document.getElementById('album-category-save')
        };

        this.initObservers();
        this.bindCorrectionEvents();
        this.bindPhotoCorrectionEvents();
        this.bindBatchCorrectionEvents();
        this.bindCategoryEvents();
        this.bindTypeFilter();
        this.bindCategoryFilter();
        this.bindFavoriteFilter();
        this.bindSortFilter();
        this.bindPageSizeFilter();
        this.bindColumnFilter();
        this.bindSidebarResize();
        this.bindSidebarToggle();
        this.bindSidebarOutsideClose();
        document.addEventListener('appearance:languagechange', () => {
            this.updatePersonContext();
            this.updateAxisMode();
            this.updateEmptyState();
            this.renderCategoryFilter();
            this.renderCategoryAssign();
            this.loadAxis();
        });
        this.updatePersonContext();
        this.updateAxisMode();
        this.applyPermissionUI();
    },

    /**
     * 用途说明：显示人物或照片分类上下文栏，并绑定返回照片分类页面事件。
     * 入参说明：无
     * 返回值说明：无
     */
    updatePersonContext() {
        const visible = State.personId > 0 || Boolean(State.category);
        if (this.elements.personBar) this.elements.personBar.classList.toggle('hidden', !visible);
        if (this.elements.personName && visible) {
            this.elements.personName.textContent = State.personId > 0
                ? (State.personName || I18nManager.t('album.person_default_name', { id: State.personId }))
                : (State.categoryName || I18nManager.t(
                    State.category === 'undetected' ? 'album.undetected_directory' : 'album.cat_directory'
                ));
        }
        if (this.elements.personBack) {
            this.elements.personBack.title = I18nManager.t('album.photo_categories_title');
            const backLabel = this.elements.personBack.querySelector('[data-i18n]');
            if (backLabel) backLabel.textContent = I18nManager.t('album.photo_categories_title');
        }
        if (this.elements.personBack && visible && !this.elements.personBack.dataset.bound) {
            this.elements.personBack.dataset.bound = '1';
            this.elements.personBack.onclick = () => {
                window.location.href = 'photo_categories.html';
            };
        }
    },

    /**
     * 用途说明：按当前仓库权限显示或隐藏删除、索引管理、人脸纠错与照片分类纠错入口，仓库成员仅保留浏览、选择和下载能力。
     * 入参说明：无
     * 返回值说明：无
     */
    applyPermissionUI() {
        const canManage = State.repoPermission === 'admin';
        const canCorrect = canManage && (State.personId > 0 || ['cat', 'undetected'].includes(State.category));
        if (this.elements.deleteSelectedBtn) this.elements.deleteSelectedBtn.classList.toggle('hidden', !canManage);
        document.querySelectorAll('.album-action-correct').forEach(button => button.classList.toggle('hidden', !canCorrect));
        const menuBtn = document.getElementById('btn-menu');
        if (menuBtn) menuBtn.classList.toggle('hidden', !canManage);
        this.updateSelectionBar();
    },

    /**
     * 用途说明：显示或切换右上角动作菜单，菜单中提供“建立索引/停止索引”入口。
     * 入参说明：event (Event) - 菜单按钮点击事件对象。
     * 返回值说明：无
     */
    showMenu(event) {
        if (State.repoPermission !== 'admin') return;
        const menuBtn = document.getElementById('btn-menu');
        if (!menuBtn) return;
        const rect = menuBtn.getBoundingClientRect();

        let menu = document.getElementById('album-action-menu');
        if (!menu) {
            menu = document.createElement('div');
            menu.id = 'album-action-menu';
            menu.className = 'dropdown-menu';
            document.body.appendChild(menu);

            // 点击菜单外部时关闭
            document.addEventListener('click', (e) => {
                if (!menu.contains(e.target) && !menuBtn.contains(e.target)) {
                    menu.classList.remove('show');
                }
            });
        }

        // 再次点击菜单按钮时关闭
        if (menu.classList.contains('show')) {
            menu.classList.remove('show');
            return;
        }

        const isScanning = App.isScanning();
        const isMetadataRefresh = isScanning && State.scanTaskType === 'metadata';
        const scanText = isScanning
            ? I18nManager.t(isMetadataRefresh ? 'file_repo.menu_stop_metadata' : 'file_repo.menu_stop_scan')
            : I18nManager.t('file_repo.menu_start_scan');
        const scanClass = isScanning ? 'menu-item text-danger' : 'menu-item';

        menu.textContent = '';
        const refreshItem = document.createElement('div');
        refreshItem.className = isScanning ? 'menu-item disabled' : 'menu-item';
        refreshItem.id = 'album-menu-refresh-metadata';
        refreshItem.textContent = I18nManager.t('file_repo.menu_refresh_metadata');
        refreshItem.setAttribute('aria-disabled', String(isScanning));
        menu.appendChild(refreshItem);

        refreshItem.onclick = () => {
            menu.classList.remove('show');
            if (!App.isScanning()) App.confirmMetadataRefresh();
        };

        const scanItem = document.createElement('div');
        scanItem.className = scanClass;
        scanItem.id = 'album-menu-scan';
        scanItem.textContent = scanText;
        menu.appendChild(scanItem);

        scanItem.onclick = () => {
            menu.classList.remove('show');
            if (App.isScanning()) App.handleStopScan();
            else App.confirmStartScan();
        };

        menu.style.top = `${rect.bottom + 5}px`;
        menu.style.left = `${rect.right - 160}px`;
        menu.classList.add('show');
    },

    /**
     * 用途说明：绑定媒体类型多选复选框，切换后重置分页并按当前勾选类型重新加载。
     * 入参说明：无
     * 返回值说明：无
     */
    bindTypeFilter() {
        const imageCheckbox = this.elements.typeImageCheckbox;
        const videoCheckbox = this.elements.typeVideoCheckbox;
        if (!imageCheckbox || !videoCheckbox) return;
        imageCheckbox.checked = State.fileTypes.has('image');
        videoCheckbox.checked = State.fileTypes.has('video');
        /** @type {(event: Event) => void} */
        const handleChange = () => {
            /** @type {Set<string>} */
            const nextTypes = new Set();
            if (imageCheckbox.checked) nextTypes.add('image');
            if (videoCheckbox.checked) nextTypes.add('video');
            const currentKey = Array.from(State.fileTypes).sort().join(',');
            const nextKey = Array.from(nextTypes).sort().join(',');
            if (currentKey === nextKey) return;
            State.fileTypes = nextTypes;
            App.loadFirstPage();
        };
        imageCheckbox.onchange = handleChange;
        videoCheckbox.onchange = handleChange;
    },

    /**
     * 用途说明：绑定分类筛选下拉框，切换后按分类重新加载列表与标尺。
     * 入参说明：无
     * 返回值说明：无
     */
    bindCategoryFilter() {
        const select = this.elements.categoryFilter;
        if (!select) return;
        select.value = String(State.userCategoryId);
        select.onchange = () => {
            /** @type {number} */
            const categoryId = Number(select.value);
            State.userCategoryId = Number.isInteger(categoryId) && categoryId > 0 ? categoryId : 0;
            App.loadFirstPage();
        };
    },

    /**
     * 用途说明：绑定“仅显示收藏”筛选复选框，切换后重置分页并重新加载。
     * 入参说明：无
     * 返回值说明：无
     */
    bindFavoriteFilter() {
        const checkbox = this.elements.favoriteFilter;
        if (!checkbox) return;
        checkbox.checked = State.favoriteOnly;
        checkbox.onchange = () => {
            State.favoriteOnly = checkbox.checked;
            App.loadFirstPage();
        };
    },

    /**
     * 用途说明：渲染分类筛选下拉框选项，保留当前选中分类；分类被删除时回退到全部分类。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCategoryFilter() {
        const select = this.elements.categoryFilter;
        if (!select) return;
        /** @type {Set<number>} */
        const validIds = new Set(State.userCategories.map(category => Number(category.id)));
        if (State.userCategoryId > 0 && !validIds.has(State.userCategoryId)) {
            State.userCategoryId = 0;
        }
        const fragment = document.createDocumentFragment();
        const allOption = document.createElement('option');
        allOption.value = '0';
        allOption.textContent = I18nManager.t('album.filter_category_all');
        fragment.appendChild(allOption);
        State.userCategories.forEach(category => {
            const option = document.createElement('option');
            option.value = String(category.id);
            option.textContent = category.name;
            fragment.appendChild(option);
        });
        select.replaceChildren(fragment);
        select.value = String(State.userCategoryId);
    },

    /**
     * 用途说明：绑定相册排序下拉框，时间默认倒序、文件名默认升序、文件大小默认倒序。
     * 入参说明：无
     * 返回值说明：无
     */
    bindSortFilter() {
        const select = this.elements.sortFilter;
        if (!select) return;
        select.value = State.sortBy;
        select.onchange = () => {
            const sortBy = select.value;
            if (!['album_time', 'file_name', 'file_size'].includes(sortBy)) return;
            State.sortBy = sortBy;
            State.orderAsc = sortBy === 'file_name';
            this.updateAxisMode();
            App.loadFirstPage();
        };
    },

    /**
     * 用途说明：读取本地保存的每页数量偏好，非法值或存储不可用时回退为 50 条。
     * 入参说明：无
     * 返回值说明：number - 50～500 之间且步长为 10 的整数。
     */
    getSavedPageSize() {
        try {
            /** @type {number} */
            const saved = Number(localStorage.getItem('album_page_size'));
            return Number.isInteger(saved) && saved >= 50 && saved <= 500 && saved % 10 === 0 ? saved : 50;
        } catch (error) {
            // 浏览器禁用本地存储时仍允许当前页面调整每页数量。
            return 50;
        }
    },

    /**
     * 用途说明：按 50～500、步长 10 生成每页数量选项，并保留当前选中值。
     * 入参说明：无
     * 返回值说明：无
     */
    buildPageSizeOptions() {
        const select = this.elements.pageSizeFilter;
        if (!select) return;
        /** @type {string} */
        const selected = select.value;
        select.textContent = '';
        for (let pageSize = 50; pageSize <= 500; pageSize += 10) {
            /** @type {HTMLOptionElement} */
            const option = document.createElement('option');
            option.value = String(pageSize);
            option.textContent = I18nManager.t('album.page_size_option', { count: pageSize });
            select.appendChild(option);
        }
        if (selected) select.value = selected;
    },

    /**
     * 用途说明：绑定每页数量下拉框，恢复本地偏好；切换仅保存配置，不刷新当前列表，下一次分页请求自动使用新数量。
     * 入参说明：无
     * 返回值说明：无
     */
    bindPageSizeFilter() {
        const select = this.elements.pageSizeFilter;
        if (!select) return;
        State.pageSize = this.getSavedPageSize();
        this.buildPageSizeOptions();
        select.value = String(State.pageSize);
        document.addEventListener('appearance:languagechange', () => this.buildPageSizeOptions());
        select.onchange = () => {
            /** @type {number} */
            const pageSize = Number(select.value);
            if (!Number.isInteger(pageSize) || pageSize < 50 || pageSize > 500 || pageSize % 10 !== 0) {
                select.value = String(State.pageSize);
                return;
            }
            State.pageSize = pageSize;
            try {
                localStorage.setItem('album_page_size', String(pageSize));
            } catch (error) {
                // 浏览器禁用本地存储时仅保留当前页面的每页数量设置。
            }
        };
    },

    /**
     * 用途说明：读取本地保存的相册列数偏好，非法值或存储不可用时回退为自适应。
     * 入参说明：无
     * 返回值说明：string - auto 或 '1'～'10'。
     */
    getSavedColumnCount() {
        try {
            const saved = localStorage.getItem('album_column_count') || 'auto';
            return /^(auto|[1-9]|10)$/.test(saved) ? saved : 'auto';
        } catch (error) {
            // 浏览器禁用本地存储时仍允许当前页面调整列数。
            return 'auto';
        }
    },

    /**
     * 用途说明：绑定显示列数下拉框，恢复本地偏好并在切换时立即更新网格，不重新请求数据。
     * 入参说明：无
     * 返回值说明：无
     */
    bindColumnFilter() {
        const select = this.elements.columnFilter;
        if (!select) return;
        State.columnCount = this.getSavedColumnCount();
        select.value = State.columnCount;
        this.applyColumnCount();
        select.onchange = () => {
            const columnCount = select.value;
            if (!/^(auto|[1-9]|10)$/.test(columnCount)) {
                select.value = State.columnCount;
                return;
            }
            State.columnCount = columnCount;
            try {
                localStorage.setItem('album_column_count', columnCount);
            } catch (error) {
                // 浏览器禁用本地存储时仅保留当前页面的列数设置。
            }
            this.applyColumnCount();
            this.updateTimelineActive();
        };
    },

    /**
     * 用途说明：将当前列数配置同步到瀑布流数据属性，由 CSS 规则选择自适应或固定列数。
     * 入参说明：无
     * 返回值说明：无
     */
    applyColumnCount() {
        if (this.elements.waterfall) {
            this.elements.waterfall.dataset.columnCount = State.columnCount;
        }
    },

    /**
     * 用途说明：读取本地保存的标尺侧边栏宽度，非法值或存储不可用时回退为40%。
     * 入参说明：无
     * 返回值说明：number - 30～80之间的宽度百分比。
     */
    getSavedSidebarWidth() {
        try {
            const saved = Number(localStorage.getItem('album_sidebar_width'));
            return Number.isFinite(saved) && saved >= 30 && saved <= 80 ? saved : 40;
        } catch (error) {
            // 浏览器禁用本地存储时仍允许当前页面调整侧边栏宽度。
            return 40;
        }
    },

    /**
     * 用途说明：保存当前标尺侧边栏宽度百分比，存储不可用时仅保留当前页面设置。
     * 入参说明：无
     * 返回值说明：无
     */
    saveSidebarWidth() {
        try {
            localStorage.setItem('album_sidebar_width', String(State.sidebarWidthPercent));
        } catch (error) {
            // 浏览器禁用本地存储时不影响拖动与本次页面显示。
        }
    },

    /**
     * 用途说明：将侧边栏宽度同步到布局CSS变量、拖动手柄无障碍属性和开关位置。
     * 入参说明：无
     * 返回值说明：无
     */
    applySidebarWidth() {
        State.sidebarWidthPercent = Math.min(80, Math.max(30, State.sidebarWidthPercent));
        if (this.elements.layout) {
            this.elements.layout.style.setProperty('--album-sidebar-width', `${State.sidebarWidthPercent}%`);
        }
        if (this.elements.sidebarResize) {
            this.elements.sidebarResize.setAttribute('aria-valuenow', String(State.sidebarWidthPercent));
            this.elements.sidebarResize.setAttribute('aria-valuetext', `${State.sidebarWidthPercent}%`);
        }
        this.updateSidebarTogglePosition();
    },

    /**
     * 用途说明：把显隐开关放在侧边栏右边缘中部；侧边栏隐藏时放在列表可见区域左边缘中部。
     * 入参说明：无
     * 返回值说明：无
     */
    updateSidebarTogglePosition() {
        const button = this.elements.sidebarToggle;
        const layout = this.elements.layout;
        if (!button || !layout) return;
        const layoutRect = layout.getBoundingClientRect();
        if (layoutRect.width <= 0) return;

        let centerX = layoutRect.left;
        let centerY = layoutRect.top + layoutRect.height / 2;
        if (State.sidebarVisible && this.elements.timeline) {
            const sidebarRect = this.elements.timeline.getBoundingClientRect();
            if (sidebarRect.height > 0) {
                centerX = sidebarRect.right + 7;
                centerY = sidebarRect.top + sidebarRect.height / 2;
            }
        }
        button.style.left = `${Math.round(centerX)}px`;
        button.style.top = `${Math.round(centerY)}px`;
    },

    /**
     * 用途说明：绑定侧边栏右边缘拖动与键盘调整，宽度限制在布局宽度的30%～80%。
     * 入参说明：无
     * 返回值说明：无
     */
    bindSidebarResize() {
        const handle = this.elements.sidebarResize;
        if (!handle) return;
        State.sidebarWidthPercent = this.getSavedSidebarWidth();
        this.applySidebarWidth();

        handle.addEventListener('pointerdown', (e) => {
            if (State.sidebarResizing || !this.elements.layout) return;
            const layoutWidth = this.elements.layout.getBoundingClientRect().width;
            if (layoutWidth <= 0) return;
            State.sidebarResizing = true;
            State.sidebarDragStartX = e.clientX;
            State.sidebarDragStartPercent = State.sidebarWidthPercent;
            State.sidebarDragLayoutWidth = layoutWidth;
            handle.classList.add('is-active');
            document.body.classList.add('album-sidebar-resizing');
            handle.setPointerCapture(e.pointerId);
            e.preventDefault();
        });

        handle.addEventListener('pointermove', (e) => {
            if (!State.sidebarResizing || State.sidebarDragLayoutWidth <= 0) return;
            const deltaPercent = (e.clientX - State.sidebarDragStartX) / State.sidebarDragLayoutWidth * 100;
            State.sidebarWidthPercent = Math.round(State.sidebarDragStartPercent + deltaPercent);
            this.applySidebarWidth();
        });

        const stopResize = (e) => {
            if (!State.sidebarResizing) return;
            State.sidebarResizing = false;
            handle.classList.remove('is-active');
            document.body.classList.remove('album-sidebar-resizing');
            if (handle.hasPointerCapture(e.pointerId)) {
                handle.releasePointerCapture(e.pointerId);
            }
            this.saveSidebarWidth();
        };
        handle.addEventListener('pointerup', stopResize);
        handle.addEventListener('pointercancel', stopResize);

        handle.addEventListener('keydown', (e) => {
            let nextWidth = State.sidebarWidthPercent;
            if (e.key === 'ArrowLeft') nextWidth -= 1;
            else if (e.key === 'ArrowRight') nextWidth += 1;
            else if (e.key === 'Home') nextWidth = 30;
            else if (e.key === 'End') nextWidth = 80;
            else return;
            e.preventDefault();
            State.sidebarWidthPercent = nextWidth;
            this.applySidebarWidth();
            this.saveSidebarWidth();
        });

        window.addEventListener('resize', () => this.updateSidebarTogglePosition());
        if ('ResizeObserver' in window && this.elements.timeline) {
            State.sidebarSizeObserver = new ResizeObserver(() => this.updateSidebarTogglePosition());
            State.sidebarSizeObserver.observe(this.elements.timeline);
        }
    },

    /**
     * 用途说明：绑定标尺侧边栏开关，点击后仅切换侧边栏显隐，不改变当前排序与筛选条件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindSidebarToggle() {
        const button = this.elements.sidebarToggle;
        if (!button) return;
        button.onclick = () => {
            State.sidebarVisible = !State.sidebarVisible;
            this.updateSidebarVisibility();
        };
    },

    /**
     * 用途说明：点击侧边栏之外的列表或页面空白区域时收起侧边栏，避免遮挡内容。
     * 入参说明：无
     * 返回值说明：无
     */
    bindSidebarOutsideClose() {
        document.addEventListener('click', (event) => {
            if (!State.sidebarVisible) return;
            const timeline = this.elements.timeline;
            const toggle = this.elements.sidebarToggle;
            /** @type {Node} */
            const target = event.target;
            if (timeline && timeline.contains(target)) return;
            if (toggle && toggle.contains(target)) return;
            if (!timeline) return;
            State.sidebarVisible = false;
            this.updateSidebarVisibility();
        });
    },

    /**
     * 用途说明：同步侧边栏、布局与开关状态；文件大小排序无标尺，保留设置区并隐藏标尺开关。
     * 入参说明：无
     * 返回值说明：无
     */
    updateSidebarVisibility() {
        const hasAxis = State.sortBy !== 'file_size';
        // 文件大小排序没有标尺，但设置区仍必须保留，避免用户无法切回其他排序。
        if (!hasAxis) State.sidebarVisible = true;
        const visible = State.sidebarVisible;
        if (this.elements.timeline) this.elements.timeline.classList.toggle('hidden', !visible);
        if (this.elements.layout) this.elements.layout.classList.toggle('sidebar-hidden', !visible);
        const button = this.elements.sidebarToggle;
        if (button) {
            button.classList.toggle('hidden', !hasAxis);
            button.classList.toggle('is-collapsed', !State.sidebarVisible);
            button.setAttribute('aria-expanded', String(visible));
            button.title = I18nManager.t(State.sidebarVisible ? 'album.sidebar_hide' : 'album.sidebar_show');
        }
        this.updateSidebarTogglePosition();
        this.updateTimelineActive();
    },

    /**
     * 用途说明：根据排序方式切换标尺：时间显示时间轴、文件名显示字母尺、文件大小完全隐藏标尺与标题。
     * 入参说明：无
     * 返回值说明：无
     */
    updateAxisMode() {
        const isSize = State.sortBy === 'file_size';
        if (this.elements.axis) this.elements.axis.classList.toggle('hidden', isSize);
        if (this.elements.axisTitle) {
            const labelKey = State.sortBy === 'file_name' ? 'album.letter_axis_label' : 'album.time_axis_label';
            this.elements.axisTitle.textContent = I18nManager.t(labelKey);
        }
        if (this.elements.timeline) {
            const hintKey = State.sortBy === 'file_name' ? 'album.letter_axis_title' : 'album.timeline_title';
            this.elements.timeline.title = I18nManager.t(hintKey);
        }
        this.updateSidebarVisibility();
        this.rebuildTimeline();
    },

    /**
     * 用途说明：初始化无限滚动哨兵监听与卡片缩略图懒加载监听。
     * 入参说明：无
     * 返回值说明：无
     */
    initObservers() {
        const scrollRoot = this.elements.list;

        State.sentinelObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) App.loadNextPage();
            });
        }, { root: scrollRoot, rootMargin: '400px 0px' });
        if (this.elements.sentinel) State.sentinelObserver.observe(this.elements.sentinel);

        // 顶部哨兵进入视口时向上加载；锚点定位由 App 串行调用同一逻辑，避免与滚动竞争
        State.topSentinelObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) App.loadPreviousPage();
            });
        }, { root: scrollRoot, rootMargin: '0px 0px 120px' });
        if (this.elements.topSentinel) State.topSentinelObserver.observe(this.elements.topSentinel);

        State.cardObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (!entry.isIntersecting) return;
                const card = entry.target;
                const info = State.cardMap.get(card.getAttribute('data-path'));
                if (info && !info.item.thumbnail_path) {
                    App.enqueueThumbnail(info.item.file_path);
                }
                State.cardObserver.unobserve(card);
            });
        }, { root: scrollRoot, rootMargin: '300px 0px' });

        // 监听滚动容器的滚动，节流更新动态标尺当前刻度与侧边栏开关位置
        // 说明：使用 setTimeout 而非 requestAnimationFrame，避免页面处于后台时帧回调暂停导致刻度长期不更新
        if (scrollRoot) {
            let scrollThrottled = false;
            scrollRoot.addEventListener('scroll', () => {
                if (scrollThrottled) return;
                scrollThrottled = true;
                window.setTimeout(() => {
                    scrollThrottled = false;
                    UIController.updateTimelineActive();
                    UIController.updateSidebarTogglePosition();
                }, 80);
            }, { passive: true });
        }
    },

    /**
     * 用途说明：绑定人脸纠错弹窗的关闭、重试、加载更多与保存事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindCorrectionEvents() {
        if (this.elements.correctionClose) this.elements.correctionClose.onclick = () => this.closeCorrection();
        if (this.elements.correctionCancel) this.elements.correctionCancel.onclick = () => this.closeCorrection();
        if (this.elements.correctionRetry) this.elements.correctionRetry.onclick = () => App.loadCorrectionData(true);
        if (this.elements.correctionMoreBtn) this.elements.correctionMoreBtn.onclick = () => App.loadMorePeople();
        if (this.elements.correctionSave) this.elements.correctionSave.onclick = () => App.saveCorrection();
        if (this.elements.correctionMask) {
            this.elements.correctionMask.addEventListener('click', (event) => {
                if (event.target === this.elements.correctionMask) this.closeCorrection();
            });
        }
        document.addEventListener('keydown', (event) => {
            // 纠错弹窗位于预览之上，Esc 优先关闭纠错弹窗并阻止继续关闭预览。
            if (event.key === 'Escape' && this.elements.correctionMask
                && !this.elements.correctionMask.classList.contains('hidden')) {
                event.stopImmediatePropagation();
                this.closeCorrection();
            }
        });
    },

    /**
     * 用途说明：绑定照片分类纠错弹窗的关闭、重试、加载更多与保存事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindPhotoCorrectionEvents() {
        if (this.elements.photoCorrectionClose) this.elements.photoCorrectionClose.onclick = () => this.closePhotoCorrection();
        if (this.elements.photoCorrectionCancel) this.elements.photoCorrectionCancel.onclick = () => this.closePhotoCorrection();
        if (this.elements.photoCorrectionRetry) this.elements.photoCorrectionRetry.onclick = () => App.loadPhotoCorrectionData();
        if (this.elements.photoCorrectionMoreBtn) this.elements.photoCorrectionMoreBtn.onclick = () => App.loadMorePhotoPeople();
        if (this.elements.photoCorrectionSave) this.elements.photoCorrectionSave.onclick = () => App.savePhotoCorrection();
        if (this.elements.photoCorrectionCategory) {
            this.elements.photoCorrectionCategory.onchange = () => {
                State.photoCorrection.selectedCategory = this.elements.photoCorrectionCategory.value;
                this.renderPhotoCorrection();
            };
        }
        if (this.elements.photoCorrectionPerson) {
            this.elements.photoCorrectionPerson.onchange = () => {
                State.photoCorrection.selectedPersonId = Number(this.elements.photoCorrectionPerson.value) || 0;
                this.renderPhotoCorrectionStatus();
            };
        }
        if (this.elements.photoCorrectionMask) {
            this.elements.photoCorrectionMask.addEventListener('click', (event) => {
                if (event.target === this.elements.photoCorrectionMask) this.closePhotoCorrection();
            });
        }
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && this.elements.photoCorrectionMask
                && !this.elements.photoCorrectionMask.classList.contains('hidden')) {
                event.stopImmediatePropagation();
                this.closePhotoCorrection();
            }
        });
    },

    /**
     * 用途说明：绑定批量照片分类纠错弹窗的关闭、重试、加载更多与保存事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindBatchCorrectionEvents() {
        if (this.elements.batchCorrectionClose) this.elements.batchCorrectionClose.onclick = () => this.closeBatchCorrection();
        if (this.elements.batchCorrectionCancel) this.elements.batchCorrectionCancel.onclick = () => this.closeBatchCorrection();
        if (this.elements.batchCorrectionRetry) this.elements.batchCorrectionRetry.onclick = () => App.loadBatchCorrectionData();
        if (this.elements.batchCorrectionMoreBtn) this.elements.batchCorrectionMoreBtn.onclick = () => App.loadMoreBatchPeople();
        if (this.elements.batchCorrectionSave) this.elements.batchCorrectionSave.onclick = () => App.saveBatchCorrection();
        if (this.elements.batchCorrectionCategory) {
            this.elements.batchCorrectionCategory.onchange = () => {
                State.batchCorrection.selectedCategory = this.elements.batchCorrectionCategory.value;
                this.renderBatchCorrection();
            };
        }
        if (this.elements.batchCorrectionPerson) {
            this.elements.batchCorrectionPerson.onchange = () => {
                State.batchCorrection.selectedPersonId = Number(this.elements.batchCorrectionPerson.value) || 0;
                this.renderBatchCorrectionStatus();
            };
        }
        if (this.elements.batchCorrectionMask) {
            this.elements.batchCorrectionMask.addEventListener('click', (event) => {
                if (event.target === this.elements.batchCorrectionMask) this.closeBatchCorrection();
            });
        }
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && this.elements.batchCorrectionMask
                && !this.elements.batchCorrectionMask.classList.contains('hidden')) {
                event.stopImmediatePropagation();
                this.closeBatchCorrection();
            }
        });
    },

    /**
     * 用途说明：绑定相册分类弹窗的关闭、重试、取消、保存与新建分类事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindCategoryEvents() {
        if (this.elements.categoryClose) this.elements.categoryClose.onclick = () => this.closeCategoryAssign();
        if (this.elements.categoryCancel) this.elements.categoryCancel.onclick = () => this.closeCategoryAssign();
        if (this.elements.categoryRetry) this.elements.categoryRetry.onclick = () => App.loadCategoryAssignData();
        if (this.elements.categorySave) this.elements.categorySave.onclick = () => App.saveCategoryAssign();
        if (this.elements.categoryAddBtn) {
            this.elements.categoryAddBtn.onclick = () => App.createCategoryFromModal();
        }
        if (this.elements.categoryNameInput) {
            this.elements.categoryNameInput.onkeydown = (event) => {
                if (event.key === 'Enter') {
                    event.preventDefault();
                    App.createCategoryFromModal();
                }
            };
        }
        if (this.elements.categoryMask) {
            this.elements.categoryMask.addEventListener('click', (event) => {
                if (event.target === this.elements.categoryMask) this.closeCategoryAssign();
            });
        }
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && this.elements.categoryMask
                && !this.elements.categoryMask.classList.contains('hidden')) {
                event.stopImmediatePropagation();
                this.closeCategoryAssign();
            }
        });
    },

    /**
     * 用途说明：重置并显示相册分类弹窗，默认沿用选中媒体共同拥有的分类。
     * 入参说明：paths (Array<string>) - 待设置分类的媒体路径列表。
     * 返回值说明：无
     */
    showCategoryAssign(paths) {
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        categoryState.paths = Array.isArray(paths) ? paths.slice() : [];
        categoryState.selectedId = this.resolveCommonCategoryId(categoryState.paths);
        categoryState.loading = true;
        categoryState.saving = false;
        categoryState.errorMessage = '';
        if (this.elements.categoryNameInput) this.elements.categoryNameInput.value = '';
        if (this.elements.categoryMask) {
            this.elements.categoryMask.classList.remove('hidden');
            this.elements.categoryMask.setAttribute('aria-hidden', 'false');
        }
        document.body.classList.add('album-correction-open');
        this.renderCategoryAssign();
    },

    /**
     * 用途说明：关闭相册分类弹窗并废弃未完成请求，保存过程中禁止关闭。
     * 入参说明：无
     * 返回值说明：无
     */
    closeCategoryAssign() {
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        if (categoryState.saving) return;
        categoryState.requestToken++;
        categoryState.paths = [];
        categoryState.loading = false;
        categoryState.errorMessage = '';
        if (this.elements.categoryMask) {
            this.elements.categoryMask.classList.add('hidden');
            this.elements.categoryMask.setAttribute('aria-hidden', 'true');
        }
        document.body.classList.remove('album-correction-open');
    },

    /**
     * 用途说明：计算选中媒体共同拥有的分类主键；分类不一致时回退为移出分类。
     * 入参说明：paths (Array<string>) - 媒体路径列表。
     * 返回值说明：number - 共同分类主键，0 表示无共同分类或需要移出分类。
     */
    resolveCommonCategoryId(paths) {
        /** @type {Set<string>} */
        const selectedPaths = new Set(paths);
        /** @type {Set<number>} */
        const categoryIds = new Set();
        State.items.forEach(item => {
            if (!selectedPaths.has(item.file_path)) return;
            categoryIds.add(Number(item.user_category_id) || 0);
        });
        return categoryIds.size === 1 ? Array.from(categoryIds)[0] : 0;
    },

    /**
     * 用途说明：渲染相册分类弹窗的数量、加载、错误、分类单选列表与新建分类区域。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCategoryAssign() {
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        if (!this.elements.categoryMask) return;
        if (this.elements.categoryCount) {
            this.elements.categoryCount.textContent = I18nManager.t(
                'album.category_assign_count', { count: categoryState.paths.length }
            );
        }
        const hasError = Boolean(categoryState.errorMessage);
        if (this.elements.categoryLoading) {
            this.elements.categoryLoading.classList.toggle('hidden', !categoryState.loading);
        }
        if (this.elements.categoryError) {
            this.elements.categoryError.classList.toggle('hidden', !hasError);
        }
        if (this.elements.categoryErrorText && categoryState.errorMessage) {
            this.elements.categoryErrorText.textContent = categoryState.errorMessage;
        }
        if (this.elements.categoryList) {
            this.elements.categoryList.classList.toggle('hidden', categoryState.loading || hasError);
            this.renderCategoryOptions();
        }
        if (this.elements.categoryCreate) {
            this.elements.categoryCreate.classList.toggle(
                'hidden', !State.canManageCategories || categoryState.loading || hasError
            );
        }
        if (this.elements.categoryNameInput) {
            this.elements.categoryNameInput.disabled = categoryState.saving;
        }
        if (this.elements.categoryAddBtn) {
            this.elements.categoryAddBtn.disabled = categoryState.saving;
        }
        if (this.elements.categorySave) {
            this.elements.categorySave.disabled = categoryState.loading || categoryState.saving
                || hasError || categoryState.paths.length === 0;
        }
    },

    /**
     * 用途说明：渲染分类单选列表，首项为“移出分类”，其余分类按“名称(数量)”显示。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCategoryOptions() {
        if (!this.elements.categoryList) return;
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        const fragment = document.createDocumentFragment();
        /** @type {Array<Object>} */
        const options = [{ id: 0, name: I18nManager.t('album.category_none'), photo_count: null }]
            .concat(State.userCategories);
        options.forEach(category => {
            /** @type {number} */
            const categoryId = Number(category.id) || 0;
            const option = document.createElement('label');
            option.className = 'album-category-option';
            option.classList.toggle('is-selected', categoryState.selectedId === categoryId);

            const radio = document.createElement('input');
            radio.type = 'radio';
            radio.name = 'album-category-option';
            radio.value = String(categoryId);
            radio.checked = categoryState.selectedId === categoryId;
            radio.disabled = categoryState.saving;
            radio.onchange = () => {
                categoryState.selectedId = categoryId;
                this.renderCategoryAssign();
            };
            option.appendChild(radio);

            const name = document.createElement('span');
            name.className = 'album-category-option-name';
            // 分类名称后直接附带当前分类的媒体数量，例如“家人(78)”；移出分类不显示数量
            name.textContent = category.photo_count === null || category.photo_count === undefined
                ? category.name
                : `${category.name}(${Number(category.photo_count) || 0})`;
            option.appendChild(name);
            fragment.appendChild(option);
        });
        this.elements.categoryList.replaceChildren(fragment);
    },

    /**
     * 用途说明：按当前相册打开照片分类或人脸纠错弹窗，仅管理员可操作且视频不显示入口。
     * 入参说明：item (Object) - 当前照片媒体项，包含 file_path 与 file_name。
     * 返回值说明：无
     */
    openCorrection(item) {
        if (!item || State.repoPermission !== 'admin' || item.file_type === 'video') return;
        if (['cat', 'undetected'].includes(State.category)) {
            App.loadPhotoCorrectionData(item);
            return;
        }
        if (State.personId <= 0) return;
        App.loadCorrectionData(true, item);
    },

    /**
     * 用途说明：重置并显示人脸纠错弹窗。
     * 入参说明：item (Object) - 当前照片媒体项。
     * 返回值说明：无
     */
    showCorrection(item) {
        State.correction.filePath = item.file_path;
        State.correction.faces = [];
        State.correction.people = [];
        State.correction.afterId = 0;
        State.correction.total = 0;
        State.correction.hasMore = true;
        State.correction.errorMessage = '';
        State.correction.dirtyFaces.clear();
        State.correction.selectedTargets.clear();
        if (this.elements.correctionFileName) this.elements.correctionFileName.textContent = item.file_name;
        if (this.elements.correctionMask) {
            this.elements.correctionMask.classList.remove('hidden');
            this.elements.correctionMask.setAttribute('aria-hidden', 'false');
        }
        document.body.classList.add('album-correction-open');
        this.renderCorrection();
    },

    /**
     * 用途说明：关闭人脸纠错弹窗并废弃未完成请求。
     * 入参说明：无
     * 返回值说明：无
     */
    closeCorrection() {
        if (State.correction.saving) return;
        State.correction.requestToken++;
        State.correction.filePath = '';
        State.correction.loading = false;
        State.correction.loadingMore = false;
        State.correction.saving = false;
        if (this.elements.correctionMask) {
            this.elements.correctionMask.classList.add('hidden');
            this.elements.correctionMask.setAttribute('aria-hidden', 'true');
        }
        document.body.classList.remove('album-correction-open');
    },

    /**
     * 用途说明：渲染纠错弹窗加载状态、错误提示、空状态与人物加载更多按钮。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCorrectionStatus() {
        const correction = State.correction;
        const hasError = Boolean(correction.errorMessage);
        if (this.elements.correctionLoading) this.elements.correctionLoading.classList.toggle('hidden', !correction.loading);
        if (this.elements.correctionEmpty) {
            this.elements.correctionEmpty.classList.toggle('hidden', correction.loading || hasError || correction.faces.length > 0);
        }
        if (this.elements.correctionError) this.elements.correctionError.classList.toggle('hidden', !hasError);
        if (this.elements.correctionErrorText && correction.errorMessage) this.elements.correctionErrorText.textContent = correction.errorMessage;
        if (this.elements.correctionMore) {
            this.elements.correctionMore.classList.toggle('hidden', correction.loading || hasError || !correction.hasMore || correction.faces.length === 0);
        }
        if (this.elements.correctionMoreBtn) this.elements.correctionMoreBtn.disabled = correction.loadingMore;
        if (this.elements.correctionSave) {
            this.elements.correctionSave.disabled = correction.loading || correction.saving || hasError || correction.dirtyFaces.size === 0;
        }
    },

    /**
     * 用途说明：渲染照片中的每张脸，展示裁剪头像、当前归属与人物选择下拉框。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCorrectionList() {
        if (!this.elements.correctionList) return;
        const fragment = document.createDocumentFragment();
        State.correction.faces.forEach((face, index) => {
            const row = document.createElement('div');
            row.className = 'album-correction-face';
            row.setAttribute('data-face-id', String(face.id));

            const avatar = document.createElement('img');
            avatar.className = 'album-correction-avatar';
            avatar.alt = I18nManager.t('album.correct_face_label', { index: index + 1 });
            avatar.src = PhotoCategoriesRequest.buildAvatarUrl(face.id);
            row.appendChild(avatar);

            const info = document.createElement('div');
            info.className = 'album-correction-face-info';
            const label = document.createElement('span');
            label.className = 'album-correction-face-label';
            label.textContent = I18nManager.t('album.correct_face_label', { index: index + 1 });
            info.appendChild(label);
            const current = document.createElement('span');
            current.className = 'album-correction-current';
            current.textContent = face.person_name || I18nManager.t('album.correct_unassigned');
            info.appendChild(current);
            row.appendChild(info);

            const select = document.createElement('select');
            select.className = 'input-field album-correction-select';
            select.setAttribute('aria-label', I18nManager.t('album.correct_face_label', { index: index + 1 }));
            const emptyOption = document.createElement('option');
            emptyOption.value = '';
            emptyOption.textContent = I18nManager.t('album.correct_select_person');
            select.appendChild(emptyOption);
            State.correction.people.forEach(person => {
                const option = document.createElement('option');
                option.value = String(person.id);
                option.textContent = person.name || I18nManager.t('album.person_default_name', { id: person.id });
                select.appendChild(option);
            });
            // 当前归属人物可能尚未加载到下拉框，保留该选项避免误显示为未分配。
            if (face.person_id && !State.correction.people.some(person => person.id === face.person_id)) {
                const currentOption = document.createElement('option');
                currentOption.value = String(face.person_id);
                currentOption.textContent = face.person_name || I18nManager.t('album.person_default_name', { id: face.person_id });
                select.appendChild(currentOption);
            }
            const target = State.correction.selectedTargets.has(face.id)
                ? State.correction.selectedTargets.get(face.id)
                : face.person_id;
            select.value = target ? String(target) : '';
            select.disabled = State.correction.saving;
            select.onchange = () => {
                const personId = Number(select.value);
                if (!Number.isInteger(personId) || personId <= 0) {
                    State.correction.selectedTargets.delete(face.id);
                    State.correction.dirtyFaces.delete(face.id);
                } else {
                    State.correction.selectedTargets.set(face.id, personId);
                    if (personId !== face.person_id) State.correction.dirtyFaces.add(face.id);
                    else State.correction.dirtyFaces.delete(face.id);
                }
                this.renderCorrectionStatus();
            };
            row.appendChild(select);
            fragment.appendChild(row);
        });
        this.elements.correctionList.replaceChildren(fragment);
        this.renderCorrectionStatus();
    },

    /**
     * 用途说明：刷新纠错弹窗全部状态与人物选择列表。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCorrection() {
        this.renderCorrectionStatus();
        this.renderCorrectionList();
    },

    /**
     * 用途说明：重置并显示照片分类纠错弹窗，同时加载原图预览。
     * 入参说明：item (Object) - 当前照片媒体项，包含 file_path、file_name 与 file_type。
     * 返回值说明：无
     */
    showPhotoCorrection(item) {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        correction.filePath = item.file_path;
        correction.item = item;
        correction.category = 'auto';
        correction.personId = 0;
        correction.displayName = '';
        correction.selectedCategory = 'auto';
        correction.selectedPersonId = 0;
        correction.people = [];
        correction.afterId = 0;
        correction.total = 0;
        correction.hasMore = true;
        correction.errorMessage = '';
        correction.loading = true;
        correction.loadingMore = false;
        correction.saving = false;
        if (this.elements.photoCorrectionFileName) this.elements.photoCorrectionFileName.textContent = item.file_name;
        if (this.elements.photoCorrectionPreview) {
            this.elements.photoCorrectionPreview.src = AlbumBrowseRequest.buildMediaUrl(item.file_path);
            this.elements.photoCorrectionPreview.alt = item.file_name;
        }
        if (this.elements.photoCorrectionMask) {
            this.elements.photoCorrectionMask.classList.remove('hidden');
            this.elements.photoCorrectionMask.setAttribute('aria-hidden', 'false');
        }
        document.body.classList.add('album-correction-open');
        this.renderPhotoCorrection();
    },

    /**
     * 用途说明：关闭照片分类纠错弹窗并废弃未完成请求，保存过程中禁止关闭。
     * 入参说明：无
     * 返回值说明：无
     */
    closePhotoCorrection() {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        if (correction.saving) return;
        correction.requestToken++;
        correction.filePath = '';
        correction.item = null;
        correction.loading = false;
        correction.loadingMore = false;
        correction.saving = false;
        if (this.elements.photoCorrectionMask) {
            this.elements.photoCorrectionMask.classList.add('hidden');
            this.elements.photoCorrectionMask.setAttribute('aria-hidden', 'true');
        }
        document.body.classList.remove('album-correction-open');
    },

    /**
     * 用途说明：重置并显示批量照片分类纠错弹窗，默认沿用当前相册分类。
     * 入参说明：paths (Array<string>) - 已选中的照片路径列表。
     * 返回值说明：无
     */
    showBatchCorrection(paths) {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        batch.paths = paths.slice();
        batch.selectedCategory = State.personId > 0
            ? 'person' : (['cat', 'undetected'].includes(State.category) ? State.category : 'auto');
        batch.selectedPersonId = State.personId > 0 ? State.personId : 0;
        batch.people = [];
        batch.afterId = 0;
        batch.total = 0;
        batch.hasMore = true;
        batch.errorMessage = '';
        batch.loading = true;
        batch.loadingMore = false;
        batch.saving = false;
        if (this.elements.batchCorrectionMask) {
            this.elements.batchCorrectionMask.classList.remove('hidden');
            this.elements.batchCorrectionMask.setAttribute('aria-hidden', 'false');
        }
        document.body.classList.add('album-correction-open');
        this.renderBatchCorrection();
    },

    /**
     * 用途说明：关闭批量照片分类纠错弹窗并废弃未完成请求，保存过程中禁止关闭。
     * 入参说明：无
     * 返回值说明：无
     */
    closeBatchCorrection() {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        if (batch.saving) return;
        batch.requestToken++;
        batch.paths = [];
        batch.loading = false;
        batch.loadingMore = false;
        batch.saving = false;
        if (this.elements.batchCorrectionMask) {
            this.elements.batchCorrectionMask.classList.add('hidden');
            this.elements.batchCorrectionMask.setAttribute('aria-hidden', 'true');
        }
        document.body.classList.remove('album-correction-open');
    },

    /**
     * 用途说明：渲染批量照片分类纠错弹窗的选中数量、加载、错误、人物下拉与保存按钮状态。
     * 入参说明：无
     * 返回值说明：无
     */
    renderBatchCorrectionStatus() {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        /** @type {boolean} */
        const hasError = Boolean(batch.errorMessage);
        /** @type {boolean} */
        const showForm = batch.paths.length > 0 && !batch.loading && !hasError;
        /** @type {boolean} */
        const needsPerson = batch.selectedCategory === 'person';
        /** @type {boolean} */
        const personInvalid = needsPerson && batch.selectedPersonId <= 0;
        if (this.elements.batchCorrectionCount) {
            this.elements.batchCorrectionCount.textContent = I18nManager.t(
                'album.batch_correct_selected_count', { count: batch.paths.length }
            );
        }
        if (this.elements.batchCorrectionLoading) {
            this.elements.batchCorrectionLoading.classList.toggle('hidden', !batch.loading);
        }
        if (this.elements.batchCorrectionError) {
            this.elements.batchCorrectionError.classList.toggle('hidden', !hasError);
        }
        if (this.elements.batchCorrectionErrorText && batch.errorMessage) {
            this.elements.batchCorrectionErrorText.textContent = batch.errorMessage;
        }
        if (this.elements.batchCorrectionForm) {
            this.elements.batchCorrectionForm.classList.toggle('hidden', !showForm);
        }
        if (this.elements.batchCorrectionPersonGroup) {
            this.elements.batchCorrectionPersonGroup.classList.toggle('hidden', !needsPerson);
        }
        if (this.elements.batchCorrectionCategory) {
            this.elements.batchCorrectionCategory.value = batch.selectedCategory;
            this.elements.batchCorrectionCategory.disabled = batch.saving;
        }
        if (this.elements.batchCorrectionMore) {
            this.elements.batchCorrectionMore.classList.toggle('hidden', !showForm || !needsPerson || !batch.hasMore);
        }
        if (this.elements.batchCorrectionMoreBtn) {
            this.elements.batchCorrectionMoreBtn.disabled = batch.loadingMore;
        }
        if (this.elements.batchCorrectionSave) {
            this.elements.batchCorrectionSave.disabled = !showForm || batch.saving || personInvalid;
        }
    },

    /**
     * 用途说明：渲染批量照片分类纠错的人物下拉框，并在当前人物尚未加载时保留可选项。
     * 入参说明：无
     * 返回值说明：无
     */
    renderBatchCorrectionPeople() {
        if (!this.elements.batchCorrectionPerson) return;
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        /** @type {DocumentFragment} */
        const fragment = document.createDocumentFragment();
        /** @type {HTMLOptionElement} */
        const emptyOption = document.createElement('option');
        emptyOption.value = '';
        emptyOption.textContent = I18nManager.t('album.correct_select_person');
        fragment.appendChild(emptyOption);
        batch.people.forEach(person => {
            /** @type {HTMLOptionElement} */
            const option = document.createElement('option');
            option.value = String(person.id);
            option.textContent = person.name || I18nManager.t('album.person_default_name', { id: person.id });
            fragment.appendChild(option);
        });
        if (batch.selectedPersonId > 0
            && !batch.people.some(person => person.id === batch.selectedPersonId)) {
            /** @type {HTMLOptionElement} */
            const selectedOption = document.createElement('option');
            selectedOption.value = String(batch.selectedPersonId);
            selectedOption.textContent = (batch.selectedPersonId === State.personId && State.personName)
                ? State.personName
                : I18nManager.t('album.person_default_name', { id: batch.selectedPersonId });
            fragment.appendChild(selectedOption);
        }
        this.elements.batchCorrectionPerson.replaceChildren(fragment);
        this.elements.batchCorrectionPerson.value = batch.selectedPersonId > 0
            ? String(batch.selectedPersonId) : '';
        this.elements.batchCorrectionPerson.disabled = batch.saving;
    },

    /**
     * 用途说明：刷新批量照片分类纠错弹窗的全部交互状态。
     * 入参说明：无
     * 返回值说明：无
     */
    renderBatchCorrection() {
        this.renderBatchCorrectionPeople();
        this.renderBatchCorrectionStatus();
    },

    /**
     * 用途说明：渲染照片分类纠错弹窗的加载、错误、人物下拉与保存按钮状态。
     * 入参说明：无
     * 返回值说明：无
     */
    renderPhotoCorrectionStatus() {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        /** @type {boolean} */
        const hasError = Boolean(correction.errorMessage);
        /** @type {boolean} */
        const showForm = Boolean(correction.filePath) && !correction.loading && !hasError;
        /** @type {boolean} */
        const needsPerson = correction.selectedCategory === 'person';
        /** @type {boolean} */
        const personInvalid = needsPerson && correction.selectedPersonId <= 0;
        if (this.elements.photoCorrectionLoading) {
            this.elements.photoCorrectionLoading.classList.toggle('hidden', !correction.loading);
        }
        if (this.elements.photoCorrectionError) this.elements.photoCorrectionError.classList.toggle('hidden', !hasError);
        if (this.elements.photoCorrectionErrorText && correction.errorMessage) {
            this.elements.photoCorrectionErrorText.textContent = correction.errorMessage;
        }
        if (this.elements.photoCorrectionForm) this.elements.photoCorrectionForm.classList.toggle('hidden', !showForm);
        if (this.elements.photoCorrectionPersonGroup) {
            this.elements.photoCorrectionPersonGroup.classList.toggle('hidden', !needsPerson);
        }
        if (this.elements.photoCorrectionCategory) {
            this.elements.photoCorrectionCategory.value = correction.selectedCategory;
            this.elements.photoCorrectionCategory.disabled = correction.saving;
        }
        if (this.elements.photoCorrectionMore) {
            this.elements.photoCorrectionMore.classList.toggle('hidden', !showForm || !needsPerson || !correction.hasMore);
        }
        if (this.elements.photoCorrectionMoreBtn) this.elements.photoCorrectionMoreBtn.disabled = correction.loadingMore;
        if (this.elements.photoCorrectionSave) {
            this.elements.photoCorrectionSave.disabled = !showForm || correction.saving || personInvalid;
        }
    },

    /**
     * 用途说明：渲染照片分类纠错的人物下拉框，并保留尚未加载的当前归属人物选项。
     * 入参说明：无
     * 返回值说明：无
     */
    renderPhotoCorrectionPeople() {
        if (!this.elements.photoCorrectionPerson) return;
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        /** @type {DocumentFragment} */
        const fragment = document.createDocumentFragment();
        /** @type {HTMLOptionElement} */
        const emptyOption = document.createElement('option');
        emptyOption.value = '';
        emptyOption.textContent = I18nManager.t('album.correct_select_person');
        fragment.appendChild(emptyOption);
        correction.people.forEach(person => {
            /** @type {HTMLOptionElement} */
            const option = document.createElement('option');
            option.value = String(person.id);
            option.textContent = person.name || I18nManager.t('album.person_default_name', { id: person.id });
            fragment.appendChild(option);
        });
        if (correction.personId > 0 && !correction.people.some(person => person.id === correction.personId)) {
            /** @type {HTMLOptionElement} */
            const currentOption = document.createElement('option');
            currentOption.value = String(correction.personId);
            currentOption.textContent = correction.displayName
                || I18nManager.t('album.person_default_name', { id: correction.personId });
            fragment.appendChild(currentOption);
        }
        this.elements.photoCorrectionPerson.replaceChildren(fragment);
        this.elements.photoCorrectionPerson.value = correction.selectedPersonId > 0
            ? String(correction.selectedPersonId) : '';
        this.elements.photoCorrectionPerson.disabled = correction.saving;
    },

    /**
     * 用途说明：将后端分类码转换为弹窗当前分类展示文案。
     * 入参说明：category (string|null) - person/cat/undetected 或 null。
     * 返回值说明：string - 本地化分类名称。
     */
    getPhotoCategoryLabel(category) {
        if (category === 'person') return I18nManager.t('album.people_directory');
        if (category === 'cat') return I18nManager.t('album.cat_directory');
        if (category === 'undetected') return I18nManager.t('album.undetected_directory');
        return I18nManager.t('album.category_correct_auto');
    },

    /**
     * 用途说明：刷新照片分类纠错弹窗的当前分类、人物选项与交互状态；自动识别时显示当前所在分类。
     * 入参说明：无
     * 返回值说明：无
     */
    renderPhotoCorrection() {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        if (this.elements.photoCorrectionCurrent) {
            const currentCategory = correction.category === 'auto' ? State.category : correction.category;
            this.elements.photoCorrectionCurrent.textContent = currentCategory === 'person'
                ? (correction.displayName || I18nManager.t('album.person_default_name', { id: correction.personId }))
                : this.getPhotoCategoryLabel(currentCategory);
        }
        this.renderPhotoCorrectionPeople();
        this.renderPhotoCorrectionStatus();
    },

    /**
     * 用途说明：根据媒体数据创建瀑布流卡片（含缩略图/占位图、勾选框、详情、下载、纠错与删除按钮）；人物相册额外提供整张照片分类纠错入口。
     * 入参说明：item (Object) - 媒体项 {file_path, file_name, file_type, thumbnail_path, media_width, media_height}。
     * 返回值说明：HTMLElement - 创建好的卡片元素。
     */
    createCard(item) {
        const card = document.createElement('article');
        card.className = 'album-card';
        card.setAttribute('data-path', item.file_path);

        const wrap = document.createElement('div');
        wrap.className = 'album-thumb-wrap';

        const placeholder = document.createElement('div');
        placeholder.className = 'album-placeholder';
        const mediaWidth = Number(item.media_width);
        const mediaHeight = Number(item.media_height);
        if (Number.isFinite(mediaWidth) && Number.isFinite(mediaHeight)
            && mediaWidth > 0 && mediaHeight > 0) {
            // 先按原始媒体显示比例占位；缩略图加载失败时也能保持正确比例。
            placeholder.style.setProperty('--album-media-ratio', `${mediaWidth} / ${mediaHeight}`);
        }
        const placeholderIcon = document.createElement('span');
        placeholderIcon.className = `album-placeholder-icon theme-icon ${item.file_type === 'video' ? 'icon-video' : 'icon-image'}`;
        placeholderIcon.setAttribute('aria-hidden', 'true');
        const placeholderText = document.createElement('span');
        placeholderText.className = 'album-placeholder-text';
        placeholderText.textContent = I18nManager.t('album.thumbnail_generating');
        placeholder.appendChild(placeholderIcon);
        placeholder.appendChild(placeholderText);

        const img = document.createElement('img');
        img.className = 'album-thumb hidden';
        img.alt = item.file_name;
        // 注意：此处不能使用 loading="lazy"。
        // 缩略图在加载完成前处于 hidden（display:none）状态，而浏览器对 display:none 的懒加载图片
        // 不会发起网络请求，导致 onload 永不触发、占位文案永远停留在“缩略图生成中”。
        // 按需加载已由卡片可见性观察器（cardObserver）控制，这里无需再懒加载。
        img.onerror = () => this.handleThumbError(item.file_path);
        img.onload = () => {
            img.classList.remove('hidden');
            placeholder.classList.add('hidden');
        };

        wrap.appendChild(placeholder);
        wrap.appendChild(img);

        // 收藏按钮：左上角，红色实心表示已收藏，空心表示未收藏
        const favoriteBtn = document.createElement('button');
        favoriteBtn.type = 'button';
        favoriteBtn.className = 'album-card-favorite';
        favoriteBtn.classList.toggle('is-favorite', Boolean(item.is_favorite));
        favoriteBtn.title = I18nManager.t(item.is_favorite ? 'album.favorite_remove' : 'album.favorite_add');
        const favoriteIcon = document.createElement('span');
        favoriteIcon.className = `theme-icon ${item.is_favorite ? 'icon-heart-filled' : 'icon-heart'}`;
        favoriteIcon.setAttribute('aria-hidden', 'true');
        favoriteBtn.appendChild(favoriteIcon);
        favoriteBtn.onclick = (e) => {
            e.stopPropagation();
            App.toggleFavorite(item);
        };
        wrap.appendChild(favoriteBtn);

        if (item.file_type === 'video') {
            const badge = document.createElement('span');
            badge.className = 'album-type-badge';
            badge.textContent = I18nManager.t('album.video_badge');
            wrap.appendChild(badge);
        }

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.className = 'album-check';
        checkbox.title = I18nManager.t('album.select_item');
        checkbox.checked = State.selected.has(item.file_path);
        checkbox.onclick = (e) => e.stopPropagation();
        checkbox.onchange = (e) => App.toggleSelection(item.file_path, e.target.checked);
        wrap.appendChild(checkbox);

        const actions = document.createElement('div');
        actions.className = 'album-actions';

        // 详情按钮放在操作行最左侧，与下载按钮共用尺寸和半透明悬停效果
        const detailBtn = document.createElement('button');
        detailBtn.type = 'button';
        detailBtn.className = 'album-action-btn album-action-detail';
        detailBtn.title = I18nManager.t('album.detail_open');
        const detailIcon = document.createElement('span');
        detailIcon.className = 'theme-icon icon-info';
        detailIcon.setAttribute('aria-hidden', 'true');
        detailBtn.appendChild(detailIcon);
        detailBtn.onclick = (e) => {
            e.stopPropagation();
            this.showDetail(item);
        };
        actions.appendChild(detailBtn);

        const downloadBtn = document.createElement('button');
        downloadBtn.type = 'button';
        downloadBtn.className = 'album-action-btn';
        downloadBtn.title = I18nManager.t('album.download');
        const downloadIcon = document.createElement('span');
        downloadIcon.className = 'theme-icon icon-download';
        downloadIcon.setAttribute('aria-hidden', 'true');
        downloadBtn.appendChild(downloadIcon);
        downloadBtn.onclick = (e) => {
            e.stopPropagation();
            App.downloadFiles([item.file_path]);
        };
        actions.appendChild(downloadBtn);
        if (State.repoPermission === 'admin' && item.file_type !== 'video'
            && (State.personId > 0 || ['cat', 'undetected'].includes(State.category))) {
            const correctBtn = document.createElement('button');
            correctBtn.type = 'button';
            correctBtn.className = 'album-action-btn album-action-correct';
            correctBtn.title = I18nManager.t(State.category ? 'album.category_correct_open' : 'album.correct_open');
            const correctIcon = document.createElement('span');
            correctIcon.className = 'theme-icon icon-tools';
            correctIcon.setAttribute('aria-hidden', 'true');
            correctBtn.appendChild(correctIcon);
            correctBtn.onclick = (e) => {
                e.stopPropagation();
                this.openCorrection(item);
            };
            actions.appendChild(correctBtn);
            if (State.personId > 0) {
                const photoCategoryBtn = document.createElement('button');
                photoCategoryBtn.type = 'button';
                photoCategoryBtn.className = 'album-action-btn album-action-photo-correct';
                photoCategoryBtn.title = I18nManager.t('album.category_correct_open');
                const photoCategoryIcon = document.createElement('span');
                photoCategoryIcon.className = 'theme-icon icon-tools';
                photoCategoryIcon.setAttribute('aria-hidden', 'true');
                photoCategoryBtn.appendChild(photoCategoryIcon);
                photoCategoryBtn.onclick = (e) => {
                    e.stopPropagation();
                    App.loadPhotoCorrectionData(item);
                };
                actions.appendChild(photoCategoryBtn);
            }
        }
        if (State.repoPermission === 'admin') {
            const deleteBtn = document.createElement('button');
            deleteBtn.type = 'button';
            deleteBtn.className = 'album-action-btn album-action-danger';
            deleteBtn.title = I18nManager.t('album.delete');
            const deleteIcon = document.createElement('span');
            deleteIcon.className = 'theme-icon icon-trash';
            deleteIcon.setAttribute('aria-hidden', 'true');
            deleteBtn.appendChild(deleteIcon);
            deleteBtn.onclick = (e) => {
                e.stopPropagation();
                App.deleteFiles([item.file_path], false);
            };
            actions.appendChild(deleteBtn);
        }
        wrap.appendChild(actions);

        card.appendChild(wrap);
        card.onclick = () => this.openPreview(item.file_path);

        State.cardMap.set(item.file_path, {
            card: card,
            item: item,
            img: img,
            placeholder: placeholder,
            placeholderText: placeholderText,
            favoriteBtn: favoriteBtn,
            favoriteIcon: favoriteIcon
        });

        if (item.thumbnail_path) {
            this.applyThumbnail(item.file_path, item.thumbnail_path);
        }
        if (State.selected.has(item.file_path)) card.classList.add('selected');

        if (State.cardObserver) State.cardObserver.observe(card);
        return card;
    },

    /**
     * 用途说明：将缩略图地址应用到卡片，并切换显示图片。
     * 入参说明：filePath (string) - 媒体路径；thumbPath (string) - 缩略图物理路径。
     * 返回值说明：无
     */
    applyThumbnail(filePath, thumbPath) {
        const info = State.cardMap.get(filePath);
        if (!info) return;
        info.item.thumbnail_path = thumbPath;
        info.placeholderText.textContent = I18nManager.t('album.thumbnail_generating');
        info.img.src = AlbumBrowseRequest.buildThumbnailUrl(thumbPath);
    },

    /**
     * 用途说明：缩略图加载失败时展示占位图，并最多触发一次重新生成。
     * 入参说明：filePath (string) - 媒体路径。
     * 返回值说明：无
     */
    handleThumbError(filePath) {
        const info = State.cardMap.get(filePath);
        if (!info) return;
        info.img.classList.add('hidden');
        info.placeholder.classList.remove('hidden');
        info.placeholderText.textContent = I18nManager.t('album.thumbnail_failed');

        // 旧缩略图路径失效时允许重新请求一次，避免死循环
        if (!info.card.dataset.retried) {
            info.card.dataset.retried = '1';
            info.item.thumbnail_path = null;
            App.enqueueThumbnail(filePath);
        }
    },

    /**
     * 用途说明：缩略图生成失败时更新占位文案。
     * 入参说明：filePath (string) - 媒体路径。
     * 返回值说明：无
     */
    markThumbnailFailed(filePath) {
        const info = State.cardMap.get(filePath);
        if (!info || info.item.thumbnail_path) return;
        info.img.classList.add('hidden');
        info.placeholder.classList.remove('hidden');
        info.placeholderText.textContent = I18nManager.t('album.thumbnail_failed');
    },

    /**
     * 用途说明：解析媒体项所属分组；时间使用拍摄/修改日期，文件名使用后端返回的拼音首字母，大小使用统一分组。
     * 入参说明：item (Object) - 媒体项，包含时间字段与 filename_initial。
     * 返回值说明：string - 当前排序方式对应的分组键。
     */
    resolveGroupKey(item) {
        if (State.sortBy === 'file_name') {
            const initial = String(item.filename_initial || '').toUpperCase();
            return /^[A-Z]$/.test(initial) ? initial : '#';
        }
        if (State.sortBy === 'file_size') return 'size';
        const rawTime = item.file_exif_time || item.file_mtime || item.scan_time || '';
        const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(rawTime);
        return match ? match[1] + '-' + match[2] + '-' + match[3] : 'unknown';
    },

    /**
     * 用途说明：生成当前排序方式的分组标题，支持本地化日期、字母与文件大小标题。
     * 入参说明：key (string) - 当前排序方式对应的分组键。
     * 返回值说明：string - 本地化后的分组标题。
     */
    buildGroupTitle(key) {
        if (State.sortBy === 'file_size') return I18nManager.t('album.size_group_title');
        if (State.sortBy === 'file_name') return key;
        if (key === 'unknown') return I18nManager.t('album.unknown_date');
        const parts = key.split('-');
        const year = parseInt(parts[0], 10);
        const month = parseInt(parts[1], 10);
        const day = parseInt(parts[2], 10);
        if (I18nManager.currentLang === 'zh') {
            return year + '年' + month + '月' + day + '日';
        }
        return new Intl.DateTimeFormat('en-US', {
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        }).format(new Date(year, month - 1, day));
    },

    /**
     * 用途说明：创建分组标题元素，供追加与向上插入时复用。
     * 入参说明：key (string) - 当前排序方式对应的分组键。
     * 返回值说明：HTMLElement - 分组标题元素。
     */
    createGroupTitle(key) {
        const title = document.createElement('h2');
        title.className = 'album-group-title';
        title.setAttribute('data-key', key);
        title.textContent = this.buildGroupTitle(key);
        return title;
    },

    /**
     * 用途说明：确保指定分组的标题已创建，并按接口顺序追加到统一瀑布流网格。
     * 入参说明：key (string) - 当前排序方式对应的分组键。
     * 返回值说明：Object - 分组信息 { key, title, count }，标题同时作为时间轴跳转锚点。
     */
    ensureGroup(key) {
        const existing = State.groupMap.get(key);
        if (existing) return existing;

        const title = this.createGroupTitle(key);
        if (this.elements.waterfall) this.elements.waterfall.appendChild(title);

        const groupInfo = { key: key, title: title, count: 0 };
        State.groupMap.set(key, groupInfo);
        State.groupKeys.push(key);
        return groupInfo;
    },

    /**
     * 用途说明：重新加载当前排序与筛选条件下的根轴；文件名排序查询首字母，时间排序查询年份。
     * 入参说明：无
     * 返回值说明：无
     */
    loadAxis() {
        const token = ++State.axis.requestToken;
        State.axis.expandedYear = '';
        State.axis.expandedMonth = '';
        State.axis.monthItems = [];
        State.axis.dayItems = [];
        if (State.sortBy === 'file_size') {
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
            return;
        }

        const level = State.sortBy === 'file_name' ? 'initial' : 'year';
        if (level === 'initial') State.axis.initialItems = [];
        else State.axis.yearItems = [];
        State.axis.loadingLevel = level;
        this.rebuildTimeline();
        API.fetchAxis({ level }, (data) => {
            if (token !== State.axis.requestToken) return;
            if (level === 'initial') State.axis.initialItems = (data && data.items) || [];
            else State.axis.yearItems = (data && data.items) || [];
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
        }, (msg) => {
            if (token !== State.axis.requestToken) return;
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
            Toast.show(msg || I18nManager.t('album.axis_load_failed'));
        });
    },

    /**
     * 用途说明：加载指定年份下的月份轴，仅当前展开年份的最新请求可以更新界面。
     * 入参说明：year (string) - 四位年份键，例如 2024。
     * 返回值说明：无
     */
    loadMonthAxis(year) {
        const token = ++State.axis.requestToken;
        State.axis.loadingLevel = 'month';
        this.rebuildTimeline();
        API.fetchAxis({ level: 'month', year }, (data) => {
            if (token !== State.axis.requestToken || State.axis.expandedYear !== year) return;
            State.axis.monthItems = (data && data.items) || [];
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
        }, (msg) => {
            if (token !== State.axis.requestToken || State.axis.expandedYear !== year) return;
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
            Toast.show(msg || I18nManager.t('album.axis_load_failed'));
        });
    },

    /**
     * 用途说明：加载指定年份、月份下的日期轴，仅当前展开月份的最新请求可以更新界面。
     * 入参说明：year (string) - 四位年份键；month (number) - 月份，范围 1～12。
     * 返回值说明：无
     */
    loadDayAxis(year, month) {
        const token = ++State.axis.requestToken;
        const monthKey = year + '-' + String(month).padStart(2, '0');
        State.axis.loadingLevel = 'day';
        this.rebuildTimeline();
        API.fetchAxis({ level: 'day', year, month }, (data) => {
            if (token !== State.axis.requestToken || State.axis.expandedMonth !== monthKey) return;
            State.axis.dayItems = (data && data.items) || [];
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
        }, (msg) => {
            if (token !== State.axis.requestToken || State.axis.expandedMonth !== monthKey) return;
            State.axis.loadingLevel = '';
            this.rebuildTimeline();
            Toast.show(msg || I18nManager.t('album.axis_load_failed'));
        });
    },

    /**
     * 用途说明：重建动态标尺：文件名排序显示完整字母尺，时间排序按年份并懒加载月份、日期分支。
     * 入参说明：无
     * 返回值说明：无
     */
    rebuildTimeline() {
        const ticksHost = this.elements.timelineTicks;
        if (!ticksHost) return;
        ticksHost.textContent = '';
        State.timelineTicks = [];
        ticksHost.classList.toggle('hidden', State.sortBy === 'file_size');
        if (State.sortBy === 'file_size') {
            this.updateSidebarTogglePosition();
            return;
        }

        const track = document.createElement('div');
        track.className = 'album-timeline-track';

        if (State.sortBy === 'file_name') {
            const itemMap = new Map(State.axis.initialItems.map(item => [item.key, item]));
            State.axis.letters.forEach(key => {
                const item = itemMap.get(key) || { key, first_path: '', count: 0, disabled: true };
                track.appendChild(this.createAxisTick('letter', item, key, key));
            });
            ticksHost.appendChild(track);
            this.updateTimelineActive();
            this.updateSidebarTogglePosition();
            return;
        }

        if (State.axis.loadingLevel === 'year') {
            track.appendChild(this.createAxisLoading());
        }
        State.axis.yearItems.forEach(item => {
            const isUnknown = item.key === 'unknown';
            const label = isUnknown
                ? I18nManager.t('album.unknown_date')
                : this.buildYearLabel(item.key);
            track.appendChild(this.createAxisTick('year', item, label, isUnknown ? 'unknown' : ''));

            if (State.axis.expandedYear !== item.key || isUnknown) return;
            const monthBranch = document.createElement('div');
            monthBranch.className = 'album-axis-branch';
            if (State.axis.loadingLevel === 'month') {
                monthBranch.appendChild(this.createAxisLoading());
            } else {
                State.axis.monthItems.forEach(monthItem => {
                    const parts = monthItem.key.split('-');
                    const year = parts[0];
                    const month = parseInt(parts[1], 10);
                    const monthLabel = I18nManager.currentLang === 'zh'
                        ? month + I18nManager.t('album.month_suffix')
                        : new Intl.DateTimeFormat('en-US', { month: 'short' })
                            .format(new Date(parseInt(year, 10), month - 1, 1));
                    monthBranch.appendChild(this.createAxisTick('month', monthItem, monthLabel));

                    if (State.axis.expandedMonth !== monthItem.key) return;
                    const dayBranch = document.createElement('div');
                    dayBranch.className = 'album-axis-branch album-axis-day-branch';
                    if (State.axis.loadingLevel === 'day') {
                        dayBranch.appendChild(this.createAxisLoading());
                    } else {
                        State.axis.dayItems.forEach(dayItem => {
                            const day = parseInt(dayItem.key.split('-')[2], 10);
                            const dayLabel = String(day);
                            dayBranch.appendChild(this.createAxisTick('day', dayItem, dayLabel, dayItem.key));
                        });
                    }
                    monthBranch.appendChild(dayBranch);
                });
            }
            track.appendChild(monthBranch);
        });

        ticksHost.appendChild(track);
        this.updateTimelineActive();
        this.updateSidebarTogglePosition();
    },

    /**
     * 用途说明：生成年份轴的本地化标签。
     * 入参说明：year (string) - 四位年份键。
     * 返回值说明：string - 中文年份或英文年份文本。
     */
    buildYearLabel(year) {
        return I18nManager.currentLang === 'zh' ? year + I18nManager.t('album.year_suffix') : year;
    },

    /**
     * 用途说明：创建轴分支中的加载状态元素。
     * 入参说明：无
     * 返回值说明：HTMLElement - 包含圆形进度条与加载文案的元素。
     */
    createAxisLoading() {
        const loading = document.createElement('div');
        loading.className = 'album-axis-loading';
        loading.setAttribute('role', 'status');
        const spinner = document.createElement('div');
        spinner.className = 'album-loading-spinner';
        spinner.setAttribute('aria-hidden', 'true');
        const text = document.createElement('span');
        text.textContent = I18nManager.t('common.loading');
        loading.appendChild(spinner);
        loading.appendChild(text);
        return loading;
    },

    /**
     * 用途说明：创建单个轴刻度并绑定点击、键盘操作；无数据字母禁用且不可聚焦。
     * 入参说明：
     *   level (string) - 刻度层级：year / month / day / letter。
     *   item (Object) - 轴项，包含 key、first_path、count，禁用字母可带 disabled。
     *   label (string) - 刻度文案，日刻度显示当月日数。
     *   fallbackKey (string) - 列表分组键，日期轴使用完整日期，未知日期使用 unknown。
     * 返回值说明：HTMLElement - 刻度元素。
     */
    createAxisTick(level, item, label, fallbackKey) {
        const tick = document.createElement('div');
        const disabled = Boolean(item.disabled);
        const key = fallbackKey || item.key;
        let year = '';
        let month = '';
        if (level === 'year' && item.key !== 'unknown') year = item.key;
        if (level === 'month') {
            const parts = item.key.split('-');
            year = parts[0];
            month = parts[1];
        }
        if (level === 'day') {
            const parts = item.key.split('-');
            year = parts[0];
            month = parts[1];
        }

        tick.className = 'album-timeline-tick album-timeline-tick-' + level;
        tick.classList.toggle('is-disabled', disabled);
        tick.setAttribute('data-key', key);
        tick.setAttribute('data-path', item.first_path || '');
        tick.setAttribute('role', 'button');
        tick.setAttribute('tabindex', disabled ? '-1' : '0');
        tick.setAttribute('aria-disabled', String(disabled));
        tick.title = this.buildAxisTitle(level, item);
        if (label) {
            const labelEl = document.createElement('span');
            labelEl.className = 'album-timeline-label';
            labelEl.textContent = label;
            tick.appendChild(labelEl);
        }
        if (!disabled) {
            tick.onclick = () => this.handleAxisClick(level, item, key);
            tick.onkeydown = (event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    this.handleAxisClick(level, item, key);
                }
            };
        }
        State.timelineTicks.push({
            el: tick,
            level: level,
            key: key,
            year: year,
            month: month,
            path: item.first_path || '',
            disabled: disabled
        });
        return tick;
    },

    /**
     * 用途说明：生成轴刻度的悬浮提示，包含分组名称与当前筛选下的媒体数量。
     * 入参说明：level (string) - 轴层级；item (Object) - 轴项。
     * 返回值说明：string - 本地化提示文案。
     */
    buildAxisTitle(level, item) {
        let label = item.key;
        if (level === 'year') {
            label = item.key === 'unknown' ? I18nManager.t('album.unknown_date') : this.buildYearLabel(item.key);
        } else if (level === 'month') {
            const parts = item.key.split('-');
            label = this.buildYearLabel(parts[0]) + ' ' + parts[1];
        } else if (level === 'day') {
            label = this.buildGroupTitle(item.key);
        }
        return label + ' · ' + I18nManager.t('album.axis_item_count', { count: item.count || 0 });
    },

    /**
     * 用途说明：处理轴点击：年份展开月份、月份展开日期，所有层级均定位到分组首条媒体。
     * 入参说明：level (string) - 轴层级；item (Object) - 被点击轴项；fallbackKey (string) - 列表分组键。
     * 返回值说明：无
     */
    handleAxisClick(level, item, fallbackKey) {
        if (level === 'year') {
            State.axis.expandedYear = item.key;
            State.axis.expandedMonth = '';
            State.axis.monthItems = [];
            State.axis.dayItems = [];
            this.rebuildTimeline();
            if (item.key !== 'unknown') this.loadMonthAxis(item.key);
            this.jumpToMedia(item.first_path, fallbackKey);
            return;
        }
        if (level === 'month') {
            const parts = item.key.split('-');
            State.axis.expandedYear = parts[0];
            State.axis.expandedMonth = item.key;
            State.axis.dayItems = [];
            this.rebuildTimeline();
            this.loadDayAxis(parts[0], parseInt(parts[1], 10));
            this.jumpToMedia(item.first_path, fallbackKey);
            return;
        }
        this.jumpToMedia(item.first_path, fallbackKey);
    },

    /**
     * 用途说明：定位到指定媒体；已加载时平滑滚动，未加载时清空列表并从该媒体锚点加载。
     * 入参说明：filePath (string) - 目标媒体完整路径；fallbackKey (string) - 目标缺失时的分组键。
     * 返回值说明：无
     */
    jumpToMedia(filePath, fallbackKey) {
        if (!filePath) return;
        if (State.cardMap.has(filePath)) {
            this.scrollToPath(filePath, fallbackKey);
            return;
        }
        App.loadAnchorPage(filePath, () => this.scrollToPath(filePath, fallbackKey));
    },

    /**
     * 用途说明：根据当前滚动位置高亮轴刻度；时间轴同步年、月、日上下文，字母尺高亮当前首字母。
     * 入参说明：无
     * 返回值说明：无
     */
    updateTimelineActive() {
        const scrollRoot = this.elements.list;
        if (!scrollRoot || State.groupKeys.length === 0) return;

        const rootTop = scrollRoot.getBoundingClientRect().top;
        let activeKey = State.groupKeys[0];
        State.groupKeys.forEach(key => {
            const group = State.groupMap.get(key);
            if (!group) return;
            if (group.title.getBoundingClientRect().top - rootTop <= 96) activeKey = key;
        });
        State.activeGroupKey = activeKey;

        let activeYear = '';
        let activeMonth = '';
        if (State.sortBy === 'album_time' && activeKey !== 'unknown') {
            const parts = activeKey.split('-');
            activeYear = parts[0];
            activeMonth = parts[1];
        }

        State.timelineTicks.forEach(tick => {
            if (tick.disabled) return;
            let isActive = tick.key === activeKey;
            let isContext = false;
            if (tick.level === 'year') {
                isActive = tick.key === 'unknown' ? activeKey === 'unknown' : tick.year === activeYear;
                isContext = isActive;
            } else if (tick.level === 'month') {
                isActive = tick.year === activeYear && tick.month === activeMonth;
                isContext = isActive;
            }
            tick.el.classList.toggle('is-active', isActive);
            tick.el.classList.toggle('is-context', isContext);
        });
    },

    /**
     * 用途说明：平滑滚动到已加载媒体；媒体缺失时回退到对应分组标题。
     * 入参说明：filePath (string) - 媒体完整路径；fallbackKey (string) - 回退分组键。
     * 返回值说明：无
     */
    scrollToPath(filePath, fallbackKey) {
        const scrollRoot = this.elements.list;
        if (!scrollRoot) return;
        const info = State.cardMap.get(filePath);
        const group = State.groupMap.get(fallbackKey);
        const target = info ? info.card : (group ? group.title : null);
        if (!target) return;
        const offset = target.getBoundingClientRect().top
            - scrollRoot.getBoundingClientRect().top
            + scrollRoot.scrollTop
            - 12;
        scrollRoot.scrollTo({ top: Math.max(0, offset), behavior: 'smooth' });
    },

    /**
     * 用途说明：平滑滚动到指定分组标题，供列表内部定位与兼容调用使用。
     * 入参说明：key (string) - 目标分组键。
     * 返回值说明：无
     */
    scrollToGroup(key) {
        const group = State.groupMap.get(key);
        if (!group) return;
        const firstItem = State.items.find(item => this.resolveGroupKey(item) === key);
        if (firstItem) {
            this.scrollToPath(firstItem.file_path, key);
            return;
        }
        const scrollRoot = this.elements.list;
        if (!scrollRoot) return;
        const offset = group.title.getBoundingClientRect().top
            - scrollRoot.getBoundingClientRect().top
            + scrollRoot.scrollTop
            - 12;
        scrollRoot.scrollTo({ top: Math.max(0, offset), behavior: 'smooth' });
    },

    /**
     * 用途说明：移除已清空的分组标题并重建动态标尺。
     * 入参说明：key (string) - 待移除的分组键。
     * 返回值说明：无
     */
    removeGroup(key) {
        const group = State.groupMap.get(key);
        if (!group) return;
        if (group.title.parentNode) group.title.parentNode.removeChild(group.title);
        State.groupMap.delete(key);
        const index = State.groupKeys.indexOf(key);
        if (index >= 0) State.groupKeys.splice(index, 1);
        this.rebuildTimeline();
    },

    /**
     * 用途说明：渲染一页媒体卡片，按当前排序分组并严格沿用接口返回顺序追加到瀑布流。
     * 入参说明：list (Array<Object>) - 媒体项数组。
     * 返回值说明：无
     */
    appendItems(list) {
        if (!this.elements.waterfall) return;
        const previousGroupCount = State.groupKeys.length;
        list.forEach(item => {
            const groupKey = this.resolveGroupKey(item);
            const group = this.ensureGroup(groupKey);
            const card = this.createCard(item);
            const info = State.cardMap.get(item.file_path);
            if (info) info.groupKey = groupKey;
            if (this.elements.waterfall) this.elements.waterfall.appendChild(card);
            group.count += 1;
        });
        if (State.groupKeys.length !== previousGroupCount) this.rebuildTimeline();
        this.updateTimelineActive();
    },

    /**
     * 用途说明：将上一页媒体插入列表顶部，复用已有卡片与标题并按全局顺序重排 DOM。
     * 入参说明：list (Array<Object>) - 后端按全局顺序返回的上一批媒体。
     * 返回值说明：boolean - 是否实际插入了新媒体。
     */
    prependItems(list) {
        if (!this.elements.waterfall) return false;
        const existingPaths = new Set(State.items.map(item => item.file_path));
        const freshList = list.filter(item => !existingPaths.has(item.file_path));
        if (freshList.length === 0) return false;

        const oldGroups = State.groupMap;
        State.items = freshList.concat(State.items);
        State.groupMap = new Map();
        State.groupKeys = [];
        const fragment = document.createDocumentFragment();
        State.items.forEach(item => {
            const groupKey = this.resolveGroupKey(item);
            let group = State.groupMap.get(groupKey);
            if (!group) {
                const oldGroup = oldGroups.get(groupKey);
                const title = oldGroup ? oldGroup.title : this.createGroupTitle(groupKey);
                group = { key: groupKey, title: title, count: 0 };
                State.groupMap.set(groupKey, group);
                State.groupKeys.push(groupKey);
                fragment.appendChild(title);
            }
            let info = State.cardMap.get(item.file_path);
            if (info) {
                info.groupKey = groupKey;
                fragment.appendChild(info.card);
            } else {
                const card = this.createCard(item);
                info = State.cardMap.get(item.file_path);
                if (info) info.groupKey = groupKey;
                fragment.appendChild(card);
            }
            group.count += 1;
        });
        this.elements.waterfall.replaceChildren(fragment);
        this.rebuildTimeline();
        this.updateTimelineActive();
        return true;
    },

    /**
     * 用途说明：重置列表 DOM、卡片缓存与排序分组（用于搜索、切换排序或首次加载）。
     * 入参说明：无
     * 返回值说明：无
     */
    clearList() {
        State.cardMap.forEach((info, filePath) => ThumbnailQueue.cancel(filePath));
        if (this.elements.waterfall) this.elements.waterfall.textContent = '';
        State.cardMap.clear();
        State.groupMap.clear();
        State.groupKeys = [];
        State.timelineTicks = [];
        this.rebuildTimeline();
    },

    /**
     * 用途说明：根据文件路径批量移除卡片、空分组与选中状态。
     * 入参说明：filePaths (Array<string>) - 待移除的文件路径列表。
     * 返回值说明：无
     */
    removeByPaths(filePaths) {
        filePaths.forEach(filePath => {
            const info = State.cardMap.get(filePath);
            if (info) {
                if (info.card.parentNode) info.card.parentNode.removeChild(info.card);
                const group = State.groupMap.get(info.groupKey);
                if (group) {
                    group.count -= 1;
                    if (group.count <= 0) this.removeGroup(info.groupKey);
                }
            }
            State.cardMap.delete(filePath);
            State.selected.delete(filePath);
            ThumbnailQueue.cancel(filePath);
        });
        this.updateEmptyState();
    },

    /**
     * 用途说明：刷新首屏加载占位、底部翻页加载、空数据与“没有更多”提示。
     * 入参说明：无
     * 返回值说明：无
     */
    updateEmptyState() {
        const isEmpty = State.items.length === 0;
        const showInitialLoading = State.loading && isEmpty;
        const showLoadMore = State.loading && !isEmpty && State.loadDirection !== 'previous';
        const showPreviousLoading = State.loading && !isEmpty && State.loadDirection === 'previous';
        if (this.elements.totalCount) {
            this.elements.totalCount.textContent = I18nManager.t('album.total_count', { count: State.total });
        }
        if (this.elements.loadingPlaceholder) {
            this.elements.loadingPlaceholder.classList.toggle('hidden', !showInitialLoading);
            this.elements.loadingPlaceholder.setAttribute('aria-busy', String(showInitialLoading));
        }
        if (this.elements.loadPrevious) {
            this.elements.loadPrevious.classList.toggle('hidden', !showPreviousLoading);
            this.elements.loadPrevious.setAttribute('aria-busy', String(showPreviousLoading));
        }
        if (this.elements.loadMore) {
            this.elements.loadMore.classList.toggle('hidden', !showLoadMore);
            this.elements.loadMore.setAttribute('aria-busy', String(showLoadMore));
        }
        if (this.elements.waterfall) this.elements.waterfall.setAttribute('aria-busy', String(State.loading));
        if (this.elements.empty) this.elements.empty.classList.toggle('hidden', State.loading || !isEmpty);
        if (this.elements.endTip) {
            const showEnd = !isEmpty && !State.hasMore && !State.loading;
            this.elements.endTip.classList.toggle('hidden', !showEnd);
        }
    },

    /**
     * 用途说明：更新多选操作栏的显示状态与计数。
     * 入参说明：无
     * 返回值说明：无
     */
    updateSelectionBar() {
        const count = State.selected.size;
        if (this.elements.selectionBar) {
            this.elements.selectionBar.classList.toggle('hidden', count === 0);
        }
        if (this.elements.selectedCount) {
            this.elements.selectedCount.textContent = I18nManager.t('album.selected_count', { count: count });
        }
        if (this.elements.deleteSelectedBtn) {
            this.elements.deleteSelectedBtn.classList.toggle('hidden', State.repoPermission !== 'admin');
        }
        if (this.elements.correctSelectedBtn) {
            const canBatchCorrect = State.repoPermission === 'admin'
                && (State.personId > 0 || ['cat', 'undetected'].includes(State.category));
            this.elements.correctSelectedBtn.classList.toggle('hidden', !canBatchCorrect);
        }
        // 选中数量变化时同步刷新预览页的选中数量展示
        this.syncPreviewSelectionState();
    },

    /**
     * 用途说明：设置指定卡片的选中态。
     * 入参说明：filePath (string) - 媒体路径；selected (boolean) - 是否选中。
     * 返回值说明：无
     */
    setCardSelected(filePath, selected) {
        const info = State.cardMap.get(filePath);
        if (!info) return;
        info.card.classList.toggle('selected', selected);
        const checkbox = info.card.querySelector('.album-check');
        if (checkbox) checkbox.checked = selected;
    },

    /**
     * 用途说明：同步指定卡片收藏按钮的图标、颜色与悬浮提示。
     * 入参说明：filePath (string) - 媒体路径；favorite (boolean) - 是否已收藏。
     * 返回值说明：无
     */
    setCardFavorite(filePath, favorite) {
        const info = State.cardMap.get(filePath);
        if (!info) return;
        info.item.is_favorite = Boolean(favorite);
        if (info.favoriteBtn) {
            info.favoriteBtn.classList.toggle('is-favorite', Boolean(favorite));
            info.favoriteBtn.title = I18nManager.t(favorite ? 'album.favorite_remove' : 'album.favorite_add');
        }
        if (info.favoriteIcon) {
            info.favoriteIcon.className = `theme-icon ${favorite ? 'icon-heart-filled' : 'icon-heart'}`;
        }
    },

    /**
     * 用途说明：打开媒体预览弹窗。
     * 入参说明：filePath (string) - 媒体路径。
     * 返回值说明：无
     */
    openPreview(filePath) {
        const index = State.items.findIndex(item => item.file_path === filePath);
        if (index < 0) return;
        this.showPreview(index);
    },

    /**
     * 用途说明：按索引展示预览内容（图片或视频），点击预览图片可关闭弹窗。
     * 入参说明：index (number) - State.items 中的索引。
     * 返回值说明：无
     */
    showPreview(index) {
        if (index < 0 || index >= State.items.length) return;
        State.previewIndex = index;
        MediaPreview.open(State.items, index, {
            showNavigation: true,
            showSelect: true,
            showDownload: true,
            showDelete: State.repoPermission === 'admin',
            showCorrect: State.repoPermission === 'admin'
                && (State.personId > 0 || ['cat', 'undetected'].includes(State.category)),
            canShowCorrect: item => item.file_type !== 'video',
            showDetail: true,
            showFavorite: true,
            buildMediaUrl: filePath => AlbumBrowseRequest.buildMediaUrl(filePath),
            isFavorite: filePath => {
                /** @type {Object|undefined} */
                const item = State.items.find(entry => entry.file_path === filePath);
                return Boolean(item && item.is_favorite);
            },
            onFavorite: (item, nextFavorite) => App.toggleFavorite(item, nextFavorite),
            isSelected: filePath => State.selected.has(filePath),
            getSelectedCount: () => State.selected.size,
            onSelect: (item, selected) => App.toggleSelection(item.file_path, selected),
            onDownload: item => App.downloadFiles([item.file_path]),
            onDelete: item => App.deleteFiles([item.file_path], true),
            onCorrect: item => this.openCorrection(item),
            onClose: () => {
                State.previewIndex = -1;
                if (this.elements.correctionMask && !this.elements.correctionMask.classList.contains('hidden')) {
                    this.closeCorrection();
                }
                if (this.elements.photoCorrectionMask && !this.elements.photoCorrectionMask.classList.contains('hidden')) {
                    this.closePhotoCorrection();
                }
            }
        });
    },

    /**
     * 用途说明：同步预览页选中按钮的外观与提示文案。
     * 入参说明：无
     * 返回值说明：无
     */
    syncPreviewSelectionState() {
        MediaPreview.syncSelection();
    },

    /**
     * 用途说明：打开通用详情侧边栏并填充当前媒体信息。
     * 入参说明：item (Object) - 媒体项。
     * 返回值说明：无
     */
    showDetail(item) {
        MediaPreview.init();
        MediaPreview.showDetail(item);
    },

    /**
     * 用途说明：关闭通用详情侧边栏。
     * 入参说明：无
     * 返回值说明：无
     */
    closeDetail() {
        MediaPreview.closeDetail();
    },

    /**
     * 用途说明：切换上一张或下一张。
     * 入参说明：step (number) - -1 表示上一张，1 表示下一张。
     * 返回值说明：无
     */
    previewStep(step) {
        MediaPreview.step(step);
    },

    /**
     * 用途说明：关闭通用预览弹窗并重置当前预览索引。
     * 入参说明：无
     * 返回值说明：无
     */
    closePreview() {
        State.previewIndex = -1;
        MediaPreview.close();
    }
};

// --- 应用逻辑主入口 ---
const App = {
    /**
     * 用途说明：初始化应用并加载首屏数据。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        const params = new URLSearchParams(window.location.search);
        const personId = Number(params.get('person_id'));
        State.personId = Number.isInteger(personId) && personId > 0 ? personId : 0;
        State.personName = params.get('person_name') || '';
        const category = params.get('category');
        State.category = State.personId > 0 || !['cat', 'undetected'].includes(category) ? '' : category;
        State.categoryName = params.get('category_name') || '';
        UIController.init();
        this.bindToolbarActions();
        API.getCurrentUser(
            (data) => {
                State.repoPermission = data.repo_permission || '';
                State.canManageCategories = data.is_admin === true || State.repoPermission === 'admin';
                UIController.applyPermissionUI();
                this.loadUserCategories(null, true);
                this.loadFirstPage();
                if (State.repoPermission === 'admin') this.checkScanStatus();
            },
            () => {
                // 权限获取失败时按只读成员处理，避免误展示删除入口
                State.repoPermission = '';
                State.canManageCategories = false;
                UIController.applyPermissionUI();
                this.loadUserCategories(null, true);
                this.loadFirstPage();
            }
        );
    },

    /**
     * 用途说明：加载纠错所需照片人脸与人物选项，首次加载时清空旧数据。
     * 入参说明：reset (boolean) - 是否重新加载首批数据；item (Object) - 可选照片媒体项，首次打开时传入。
     * 返回值说明：无
     */
    loadCorrectionData(reset, item) {
        if (item) UIController.showCorrection(item);
        if (!State.correction.filePath) return;
        const token = ++State.correction.requestToken;
        if (reset) {
            State.correction.faces = [];
            State.correction.people = [];
            State.correction.afterId = 0;
            State.correction.total = 0;
            State.correction.hasMore = true;
            State.correction.errorMessage = '';
            State.correction.dirtyFaces.clear();
            State.correction.selectedTargets.clear();
        }
        State.correction.loading = true;
        UIController.renderCorrection();

        /** @type {number} */
        let pending = 2;
        const finishOne = () => {
            pending--;
            if (pending === 0 && token === State.correction.requestToken) {
                State.correction.loading = false;
                UIController.renderCorrection();
            }
        };
        const failOne = (message) => {
            if (token !== State.correction.requestToken) return;
            State.correction.errorMessage = State.correction.errorMessage || message;
        };

        API.getFileFaces(State.correction.filePath, (data) => {
            if (token !== State.correction.requestToken) return;
            State.correction.faces = (data && data.faces) || [];
            finishOne();
        }, (message) => {
            if (token !== State.correction.requestToken) return;
            failOne(message || I18nManager.t('album.correct_load_failed'));
            finishOne();
        });
        API.listPeople(0, (data) => {
            if (token !== State.correction.requestToken) return;
            State.correction.people = (data && data.list) || [];
            State.correction.total = Number(data && data.total) || 0;
            State.correction.afterId = State.correction.people.length > 0
                ? Number(State.correction.people[State.correction.people.length - 1].id) : 0;
            State.correction.hasMore = Boolean(data && data.cluster_pending)
                || (State.correction.people.length > 0 && State.correction.people.length < State.correction.total);
            finishOne();
        }, (message) => {
            if (token !== State.correction.requestToken) return;
            failOne(message || I18nManager.t('album.people_load_failed'));
            finishOne();
        });
    },

    /**
     * 用途说明：加载照片分类纠错所需的当前分类与人物选项，无脸照片同样可打开表单。
     * 入参说明：item (Object) - 可选照片媒体项，首次打开时传入；重试时不传并沿用当前照片。
     * 返回值说明：无
     */
    loadPhotoCorrectionData(item) {
        if (item) UIController.showPhotoCorrection(item);
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        if (!correction.filePath) return;
        /** @type {number} */
        const token = ++correction.requestToken;
        correction.people = [];
        correction.afterId = 0;
        correction.total = 0;
        correction.hasMore = true;
        correction.errorMessage = '';
        correction.loading = true;
        correction.loadingMore = false;
        UIController.renderPhotoCorrection();

        /** @type {number} */
        let pending = 2;
        /**
         * 用途说明：完成一项并行加载并在全部结束后渲染表单。
         * 入参说明：无
         * 返回值说明：无
         */
        /** @type {() => void} */
        const finishOne = () => {
            pending--;
            if (pending === 0 && token === correction.requestToken) {
                correction.loading = false;
                UIController.renderPhotoCorrection();
            }
        };
        /**
         * 用途说明：记录照片分类纠错数据加载错误，仅保留首个错误。
         * 入参说明：message (string) - 接口或本地化错误文案。
         * 返回值说明：无
         */
        /** @type {(message: string) => void} */
        const failOne = (message) => {
            if (token !== correction.requestToken) return;
            correction.errorMessage = correction.errorMessage || message;
        };

        API.getPhotoFileFaces(correction.filePath, (data) => {
            if (token !== correction.requestToken) return;
            /** @type {Object} */
            const result = data || {};
            /** @type {string} */
            const category = ['person', 'cat', 'undetected'].includes(result.category) ? result.category : 'auto';
            /** @type {number} */
            const personId = Number(result.person_id) || 0;
            correction.category = category === 'person' && personId <= 0 ? 'auto' : category;
            correction.personId = category === 'person' ? personId : 0;
            correction.displayName = result.display_name || '';
            correction.selectedCategory = correction.category;
            correction.selectedPersonId = correction.personId;
            finishOne();
        }, (message) => {
            if (token !== correction.requestToken) return;
            failOne(message || I18nManager.t('album.category_correct_load_failed'));
            finishOne();
        });
        API.listPeople(0, (data) => {
            if (token !== correction.requestToken) return;
            correction.people = (data && data.list) || [];
            correction.total = Number(data && data.total) || 0;
            correction.afterId = correction.people.length > 0
                ? Number(correction.people[correction.people.length - 1].id) : 0;
            correction.hasMore = Boolean(data && data.cluster_pending)
                || (correction.people.length > 0 && correction.people.length < correction.total);
            finishOne();
        }, (message) => {
            if (token !== correction.requestToken) return;
            failOne(message || I18nManager.t('album.people_load_failed'));
            finishOne();
        });
    },

    /**
     * 用途说明：为照片分类纠错的人物下拉框继续加载下一批人物。
     * 入参说明：无
     * 返回值说明：无
     */
    loadMorePhotoPeople() {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        if (!correction.filePath || correction.loading || correction.loadingMore || !correction.hasMore) return;
        /** @type {number} */
        const token = correction.requestToken;
        correction.loadingMore = true;
        UIController.renderPhotoCorrectionStatus();
        API.listPeople(correction.afterId, (data) => {
            if (token !== correction.requestToken) return;
            /** @type {Array<Object>} */
            const list = (data && data.list) || [];
            correction.people = correction.people.concat(list);
            correction.total = Number(data && data.total) || correction.total;
            correction.afterId = list.length > 0 ? Number(list[list.length - 1].id) : correction.afterId;
            correction.hasMore = Boolean(data && data.cluster_pending)
                || (list.length > 0 && correction.people.length < correction.total);
            correction.loadingMore = false;
            UIController.renderPhotoCorrection();
        }, (message) => {
            if (token !== correction.requestToken) return;
            correction.loadingMore = false;
            UIController.renderPhotoCorrectionStatus();
            Toast.show(message || I18nManager.t('album.people_load_failed'));
        });
    },

    /**
     * 用途说明：提交照片级分类纠错，成功后关闭弹窗并刷新当前分类、总数、时间轴与分页；人工分类恢复自动后目标分类未知时重新读取第一页。
     * 入参说明：无
     * 返回值说明：无
     */
    savePhotoCorrection() {
        /** @type {PhotoCorrectionState} */
        const correction = State.photoCorrection;
        if (!correction.filePath || correction.loading || correction.saving || correction.errorMessage) return;
        if (!['person', 'cat', 'undetected', 'auto'].includes(correction.selectedCategory)) return;
        if (correction.selectedCategory === 'person' && correction.selectedPersonId <= 0) return;
        /** @type {{file_path: string, category: string, person_id?: number}} */
        const payload = {
            file_path: correction.filePath,
            category: correction.selectedCategory
        };
        if (correction.selectedCategory === 'person') payload.person_id = correction.selectedPersonId;
        correction.saving = true;
        UIController.renderPhotoCorrection();
        /** @type {number} */
        const token = correction.requestToken;
        /** @type {string} */
        const filePath = correction.filePath;
        /** @type {string} */
        const previousCategory = correction.category;
        /** @type {string} */
        const selectedCategory = correction.selectedCategory;
        /** @type {number} */
        const selectedPersonId = correction.selectedPersonId;
        /** @type {number} */
        const previousPersonId = correction.personId;
        API.correctPhotoCategory(payload, () => {
            if (token !== correction.requestToken) return;
            correction.saving = false;
            UIController.closePhotoCorrection();
            Toast.show(I18nManager.t('album.category_correct_success'));
            // 人工分类恢复自动后可能回到人物、猫或未检出，不能沿用当前所在分类推断，直接重新读取当前分类
            if (selectedCategory === 'auto' && previousCategory !== 'auto') {
                this.loadFirstPage();
                return;
            }
            /** @type {string} */
            const previousEffectiveCategory = previousCategory === 'auto' ? State.category : previousCategory;
            /** @type {string} */
            const selectedEffectiveCategory = selectedCategory === 'auto'
                ? State.category : selectedCategory;
            /** @type {boolean} */
            const categoryChanged = selectedEffectiveCategory !== previousEffectiveCategory
                || (selectedCategory === 'person' && selectedPersonId !== previousPersonId);
            if (!categoryChanged) return;
            State.items = State.items.filter(item => item.file_path !== filePath);
            State.total = Math.max(0, State.total - 1);
            UIController.removeByPaths([filePath]);
            UIController.updateSelectionBar();
            /** @type {Object|null} */
            const previewItem = MediaPreview.getCurrentItem();
            if (previewItem && previewItem.file_path === filePath) UIController.closePreview();
            UIController.loadAxis();
            if (State.hasMore) this.refillCurrentPage();
        }, (message) => {
            if (token !== correction.requestToken) return;
            correction.saving = false;
            UIController.renderPhotoCorrection();
            Toast.show(message || I18nManager.t('album.category_correct_failed'));
        });
    },

    /**
     * 用途说明：打开批量照片分类纠错弹窗，仅管理员在人物、猫与未检出相册可用。
     * 入参说明：无
     * 返回值说明：无
     */
    openBatchCorrection() {
        if (State.repoPermission !== 'admin') return;
        if (State.personId <= 0 && !['cat', 'undetected'].includes(State.category)) return;
        /** @type {Array<string>} */
        const paths = Array.from(State.selected);
        if (paths.length === 0) return;
        if (paths.length > 2000) {
            Toast.show(I18nManager.t('album.batch_correct_too_many', { count: 2000 }));
            return;
        }
        UIController.showBatchCorrection(paths);
        this.loadBatchCorrectionData();
    },

    /**
     * 用途说明：加载批量分类纠错可选人物，成功后渲染表单。
     * 入参说明：无
     * 返回值说明：无
     */
    loadBatchCorrectionData() {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        if (batch.paths.length === 0) return;
        /** @type {number} */
        const token = ++batch.requestToken;
        batch.people = [];
        batch.afterId = 0;
        batch.total = 0;
        batch.hasMore = true;
        batch.errorMessage = '';
        batch.loading = true;
        batch.loadingMore = false;
        UIController.renderBatchCorrection();
        API.listPeople(0, (data) => {
            if (token !== batch.requestToken) return;
            batch.people = (data && data.list) || [];
            batch.total = Number(data && data.total) || 0;
            batch.afterId = batch.people.length > 0
                ? Number(batch.people[batch.people.length - 1].id) : 0;
            batch.hasMore = Boolean(data && data.cluster_pending)
                || (batch.people.length > 0 && batch.people.length < batch.total);
            batch.loading = false;
            UIController.renderBatchCorrection();
        }, (message) => {
            if (token !== batch.requestToken) return;
            batch.loading = false;
            batch.errorMessage = message || I18nManager.t('album.people_load_failed');
            UIController.renderBatchCorrection();
        });
    },

    /**
     * 用途说明：为批量分类纠错的人物下拉框继续加载下一批人物。
     * 入参说明：无
     * 返回值说明：无
     */
    loadMoreBatchPeople() {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        if (batch.paths.length === 0 || batch.loading || batch.loadingMore || !batch.hasMore) return;
        /** @type {number} */
        const token = batch.requestToken;
        batch.loadingMore = true;
        UIController.renderBatchCorrectionStatus();
        API.listPeople(batch.afterId, (data) => {
            if (token !== batch.requestToken) return;
            /** @type {Array<Object>} */
            const list = (data && data.list) || [];
            batch.people = batch.people.concat(list);
            batch.total = Number(data && data.total) || batch.total;
            batch.afterId = list.length > 0 ? Number(list[list.length - 1].id) : batch.afterId;
            batch.hasMore = Boolean(data && data.cluster_pending)
                || (list.length > 0 && batch.people.length < batch.total);
            batch.loadingMore = false;
            UIController.renderBatchCorrection();
        }, (message) => {
            if (token !== batch.requestToken) return;
            batch.loadingMore = false;
            UIController.renderBatchCorrectionStatus();
            Toast.show(message || I18nManager.t('album.people_load_failed'));
        });
    },

    /**
     * 用途说明：提交多选照片的分类纠错，成功后提示更新数量并按目标分类刷新列表。
     * 入参说明：无
     * 返回值说明：无
     */
    saveBatchCorrection() {
        /** @type {BatchCorrectionState} */
        const batch = State.batchCorrection;
        if (batch.paths.length === 0 || batch.loading || batch.saving || batch.errorMessage) return;
        if (!['person', 'cat', 'undetected', 'auto'].includes(batch.selectedCategory)) return;
        if (batch.selectedCategory === 'person' && batch.selectedPersonId <= 0) return;
        /** @type {{file_paths: Array<string>, category: string, person_id?: number}} */
        const payload = {
            file_paths: batch.paths.slice(),
            category: batch.selectedCategory
        };
        if (batch.selectedCategory === 'person') payload.person_id = batch.selectedPersonId;
        /** @type {string} */
        const selectedCategory = batch.selectedCategory;
        /** @type {number} */
        const selectedPersonId = batch.selectedPersonId;
        /** @type {number} */
        const token = batch.requestToken;
        batch.saving = true;
        UIController.renderBatchCorrection();
        API.correctPhotoCategoryBatch(payload, (data) => {
            if (token !== batch.requestToken) return;
            /** @type {Object} */
            const result = data || {};
            /** @type {Array<string>} */
            const updatedPaths = Array.isArray(result.updated_paths) ? result.updated_paths : [];
            /** @type {number} */
            const updatedCount = Number(result.updated_count) || updatedPaths.length;
            /** @type {number} */
            const skippedCount = Number(result.skipped_count) || 0;
            batch.saving = false;
            UIController.closeBatchCorrection();
            Toast.show(skippedCount > 0
                ? I18nManager.t('album.batch_correct_partial', { updated: updatedCount, skipped: skippedCount })
                : I18nManager.t('album.batch_correct_success', { count: updatedCount }));
            this.applyBatchCorrectionResult(selectedCategory, selectedPersonId, updatedPaths);
        }, (message) => {
            if (token !== batch.requestToken) return;
            batch.saving = false;
            UIController.renderBatchCorrection();
            Toast.show(message || I18nManager.t('album.category_correct_failed'));
        });
    },

    /**
     * 用途说明：批量纠错成功后清空选择，并根据目标分类决定保留或移除当前相册中的卡片。
     * 入参说明：
     *   category (string) - 批量纠错目标分类；personId (number) - 人物分类目标 ID；updatedPaths (Array<string>) - 已更新照片路径。
     * 返回值说明：无
     */
    applyBatchCorrectionResult(category, personId, updatedPaths) {
        this.clearSelection();
        if (!updatedPaths || updatedPaths.length === 0) return;
        // 恢复自动识别后照片可能回到人物、猫或未检出，不能沿用当前所在分类推断，直接重新读取当前分类
        if (category === 'auto') {
            this.loadFirstPage();
            return;
        }
        /** @type {boolean} */
        const staysInCurrentAlbum = (State.personId > 0 && category === 'person' && personId === State.personId)
            || (State.personId <= 0 && category !== 'person' && State.category === category);
        if (staysInCurrentAlbum) return;
        /** @type {Set<string>} */
        const updatedSet = new Set(updatedPaths);
        /** @type {number} */
        const removedCount = State.items.filter(item => updatedSet.has(item.file_path)).length;
        State.items = State.items.filter(item => !updatedSet.has(item.file_path));
        State.total = Math.max(0, State.total - removedCount);
        /** @type {Object|null} */
        const previewItem = MediaPreview.getCurrentItem();
        if (previewItem && updatedSet.has(previewItem.file_path)) UIController.closePreview();
        UIController.removeByPaths(updatedPaths);
        UIController.updateSelectionBar();
        UIController.loadAxis();
        if (State.hasMore) this.refillCurrentPage();
    },

    /**
     * 用途说明：为纠错下拉框继续加载下一批人物，并保留已选归属。
     * 入参说明：无
     * 返回值说明：无
     */
    loadMorePeople() {
        const correction = State.correction;
        if (correction.loading || correction.loadingMore || !correction.hasMore) return;
        const token = correction.requestToken;
        correction.loadingMore = true;
        UIController.renderCorrectionStatus();
        API.listPeople(correction.afterId, (data) => {
            if (token !== correction.requestToken) return;
            const list = (data && data.list) || [];
            correction.people = correction.people.concat(list);
            correction.total = Number(data && data.total) || correction.total;
            correction.afterId = list.length > 0 ? Number(list[list.length - 1].id) : correction.afterId;
            correction.hasMore = Boolean(data && data.cluster_pending)
                || (list.length > 0 && correction.people.length < correction.total);
            correction.loadingMore = false;
            UIController.renderCorrection();
        }, (message) => {
            if (token !== correction.requestToken) return;
            correction.loadingMore = false;
            UIController.renderCorrectionStatus();
            Toast.show(message || I18nManager.t('album.people_load_failed'));
        });
    },

    /**
     * 用途说明：顺序提交已修改的人脸归属，全部成功后关闭弹窗；若照片不再属于当前人物则从列表移除。
     * 入参说明：无
     * 返回值说明：无
     */
    saveCorrection() {
        const correction = State.correction;
        if (correction.saving || correction.loading || correction.dirtyFaces.size === 0) return;
        const changes = Array.from(correction.dirtyFaces).map(faceId => {
            const face = correction.faces.find(item => item.id === faceId);
            return face ? { faceId, personId: correction.selectedTargets.get(faceId) } : null;
        }).filter(change => change && Number.isInteger(change.personId) && change.personId > 0);
        if (changes.length === 0) return;

        correction.saving = true;
        UIController.renderCorrection();
        const token = correction.requestToken;
        const filePath = correction.filePath;
        /** @type {number} */
        let index = 0;
        const submitNext = () => {
            if (token !== correction.requestToken) return;
            if (index >= changes.length) {
                correction.saving = false;
                UIController.closeCorrection();
                Toast.show(I18nManager.t('album.correct_success'));
                const stillBelongs = correction.faces.some(face => face.person_id === State.personId);
                const previewItem = MediaPreview.getCurrentItem();
                const wasPreviewingFile = Boolean(previewItem && previewItem.file_path === filePath);
                if (!stillBelongs) {
                    State.items = State.items.filter(item => item.file_path !== filePath);
                    State.total = Math.max(0, State.total - 1);
                    UIController.removeByPaths([filePath]);
                    UIController.updateSelectionBar();
                    if (wasPreviewingFile) UIController.closePreview();
                    UIController.loadAxis();
                    if (State.hasMore) this.refillCurrentPage();
                }
                return;
            }
            const change = changes[index];
            API.correctFace(change.faceId, change.personId, () => {
                const face = correction.faces.find(item => item.id === change.faceId);
                if (face) {
                    face.person_id = change.personId;
                    const person = correction.people.find(item => item.id === change.personId);
                    face.person_name = person
                        ? (person.name || I18nManager.t('album.person_default_name', { id: person.id }))
                        : face.person_name;
                }
                correction.dirtyFaces.delete(change.faceId);
                correction.selectedTargets.delete(change.faceId);
                index++;
                submitNext();
            }, (message) => {
                if (token !== correction.requestToken) return;
                correction.saving = false;
                UIController.renderCorrection();
                Toast.show(message || I18nManager.t('album.correct_failed'));
            });
        };
        submitNext();
    },

    /**
     * 用途说明：判断当前是否处于索引扫描中。
     * 入参说明：无
     * 返回值说明：boolean - 正在扫描返回 true，否则返回 false。
     */
    isScanning() {
        return State.scanInterval !== null;
    },

    /**
     * 用途说明：弹出确认框，询问是否补全当前索引中缺少的媒体信息。
     * 入参说明：无
     * 返回值说明：无
     */
    confirmMetadataRefresh() {
        if (State.repoPermission !== 'admin' || this.isScanning()) return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('file_repo.metadata_refresh_confirm_title'),
            message: I18nManager.t('file_repo.metadata_refresh_confirm_msg'),
            confirmText: I18nManager.t('file_repo.menu_refresh_metadata'),
            onConfirm: () => this.handleMetadataRefresh()
        });
    },

    /**
     * 用途说明：启动缺失信息补全任务，并恢复索引任务状态轮询。
     * 入参说明：无
     * 返回值说明：无
     */
    handleMetadataRefresh() {
        State.scanTaskType = 'metadata';
        API.refreshMetadata(
            () => {
                Toast.show(I18nManager.t('file_repo.metadata_refresh_started'));
                this.startScanPolling();
            },
            (msg) => {
                State.scanTaskType = '';
                Toast.show(msg);
            }
        );
    },

    /**
     * 用途说明：弹出确认框询问是否开始建立索引，支持选择重新扫描全部索引。
     * 入参说明：无
     * 返回值说明：无
     */
    confirmStartScan() {
        if (State.repoPermission !== 'admin') return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('file_repo.scan_confirm_title'),
            message: I18nManager.t('file_repo.scan_confirm_msg'),
            checkbox: { label: I18nManager.t('file_repo.scan_rebuild_label'), checked: false },
            confirmText: I18nManager.t('file_repo.menu_start_scan'),
            onConfirm: (fullScan) => this.handleStartScan(fullScan)
        });
    },

    /**
     * 用途说明：调用接口启动索引扫描任务，并恢复任务状态轮询。
     * 入参说明：fullScan (boolean) - 是否进行全量扫描。
     * 返回值说明：无
     */
    handleStartScan(fullScan = false) {
        State.scanTaskType = 'scan';
        API.startScan(fullScan,
            () => {
                Toast.show(I18nManager.t('file_repo.scan_started'));
                this.startScanPolling();
            },
            (msg) => {
                State.scanTaskType = '';
                Toast.show(msg);
            }
        );
    },

    /**
     * 用途说明：调用接口停止正在进行的索引扫描任务。
     * 入参说明：无
     * 返回值说明：无
     */
    handleStopScan() {
        API.stopScan(
            () => Toast.show(I18nManager.t('file_repo.stop_cmd_sent')),
            (msg) => Toast.show(msg)
        );
    },

    /**
     * 用途说明：实时轮询扫描任务状态，完成后刷新相册列表，不显示进度遮罩。
     * 入参说明：无
     * 返回值说明：无
     */
    startScanPolling() {
        if (State.scanInterval) clearInterval(State.scanInterval);
        State.scanInterval = setInterval(() => {
            API.getScanProgress(
                (data) => {
                    if (data.status !== ProgressStatus.PROCESSING) {
                        /** @type {string} */
                        const taskType = State.scanTaskType;
                        this.stopScanPolling();
                        if (data.status === ProgressStatus.COMPLETED) {
                            Toast.show(I18nManager.t(
                                taskType === 'metadata' ? 'file_repo.metadata_refresh_finished' : 'file_repo.scan_finished'
                            ));
                            this.loadFirstPage();
                        }
                    }
                },
                (msg) => {
                    this.stopScanPolling();
                    Toast.show(msg);
                }
            );
        }, 1000);
    },

    /**
     * 用途说明：停止扫描任务状态轮询。
     * 入参说明：无
     * 返回值说明：无
     */
    stopScanPolling() {
        if (State.scanInterval) {
            clearInterval(State.scanInterval);
            State.scanInterval = null;
        }
        State.scanTaskType = '';
    },

    /**
     * 用途说明：页面初始化时检查是否已有正在运行的扫描任务，若有则恢复状态轮询。
     * 入参说明：无
     * 返回值说明：无
     */
    checkScanStatus() {
        API.getScanProgress(
            (data) => {
                if (data.status === ProgressStatus.PROCESSING) {
                    State.scanTaskType = 'scan';
                    this.startScanPolling();
                }
            },
            () => {}
        );
    },

    /**
     * 用途说明：绑定多选操作栏按钮事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindToolbarActions() {
        const {
            downloadSelectedBtn, deleteSelectedBtn, cancelSelectionBtn,
            correctSelectedBtn, categorySelectedBtn
        } = UIController.elements;
        if (downloadSelectedBtn) {
            downloadSelectedBtn.onclick = () => this.downloadFiles(Array.from(State.selected));
        }
        if (categorySelectedBtn) {
            categorySelectedBtn.onclick = () => this.openCategoryAssign(Array.from(State.selected));
        }
        if (correctSelectedBtn) {
            correctSelectedBtn.onclick = () => this.openBatchCorrection();
        }
        if (deleteSelectedBtn) {
            deleteSelectedBtn.onclick = () => this.deleteFiles(Array.from(State.selected), false);
        }
        if (cancelSelectionBtn) {
            cancelSelectionBtn.onclick = () => this.clearSelection();
        }
    },

    /**
     * 用途说明：处理搜索回调，重置分页后按关键词加载。
     * 入参说明：content (string) - 搜索关键词。
     * 返回值说明：无
     */
    handleSearch(content) {
        State.search = content || '';
        this.loadFirstPage();
    },

    /**
     * 用途说明：加载第一页数据（搜索/初始化时调用）。
     * 入参说明：无
     * 返回值说明：无
     */
    loadFirstPage() {
        State.cursorPath = '';
        State.hasPrevious = false;
        State.loadDirection = '';
        State.items = [];
        State.total = 0;
        State.hasMore = true;
        State.loading = false;
        State.queryToken++;
        State.selected.clear();
        this.clearSelection();
        UIController.clearList();
        UIController.loadAxis();
        this.loadPage('');
    },

    /**
     * 用途说明：以当前最后一条媒体路径为游标加载下一页数据（无限滚动触发）。
     * 入参说明：无
     * 返回值说明：无
     */
    loadNextPage() {
        if (State.loading || !State.hasMore) return;
        this.loadPage(State.cursorPath);
    },

    /**
     * 用途说明：按媒体路径游标执行分页请求并渲染结果，空路径表示第一页。
     * 入参说明：cursorPath (string) - 上一条已加载媒体的完整路径，空字符串表示第一页。
     * 返回值说明：无
     */
    loadPage(cursorPath) {
        State.loading = true;
        State.loadDirection = 'next';
        UIController.updateEmptyState();
        const token = State.queryToken;

        API.fetchList(cursorPath, (data) => {
            if (token !== State.queryToken) return;
            const list = (data && data.list) || [];
            const existing = new Set(State.items.map(item => item.file_path));
            const freshList = list.filter(item => !existing.has(item.file_path));
            // 翻页时后端不再重复统计总数，仅在返回有效总数（首批或锚点定位）时更新
            if (data && typeof data.total === 'number' && data.total > 0) State.total = data.total;
            State.items = State.items.concat(freshList);
            if (list.length > 0) State.cursorPath = list[list.length - 1].file_path;
            State.hasMore = list.length > 0 && State.items.length < State.total;
            State.loading = false;

            UIController.appendItems(freshList);
            UIController.updateEmptyState();
            this.maybeLoadMore();
        }, (msg) => {
            if (token !== State.queryToken) return;
            State.loading = false;
            State.hasMore = false;
            Toast.show(msg || I18nManager.t('album.load_failed'));
            UIController.updateEmptyState();
        });
    },

    /**
     * 用途说明：以当前已加载第一条媒体为锚点反向加载上一批，并保持原视口位置不跳动。
     * 入参说明：onLoaded (Function) - 可选回调，上一批处理完成或请求失败后执行。
     * 返回值说明：无
     */
    loadPreviousPage(onLoaded) {
        if (State.loading || !State.hasPrevious || State.items.length === 0) {
            if (typeof onLoaded === 'function') onLoaded();
            return;
        }
        const firstPath = State.items[0].file_path;
        const token = State.queryToken;
        State.loading = true;
        State.loadDirection = 'previous';
        UIController.updateEmptyState();

        API.fetchListByCursor({ before_path: firstPath }, (data) => {
            if (token !== State.queryToken) return;
            const list = (data && data.list) || [];
            // 上翻页同样沿用首批总数，避免重复全表计数
            if (data && typeof data.total === 'number' && data.total > 0) State.total = data.total;
            const anchorCard = State.cardMap.get(firstPath);
            const oldTop = anchorCard ? anchorCard.card.getBoundingClientRect().top : null;
            const inserted = UIController.prependItems(list);
            State.hasPrevious = list.length > 0 && State.items.length < State.total;
            State.loading = false;
            UIController.updateEmptyState();
            State.loadDirection = '';

            // 用原首张卡片的新旧视口坐标差修正滚动值，抵消顶部插入造成的高度变化
            if (inserted && anchorCard && oldTop !== null) {
                const scrollRoot = UIController.elements.list;
                if (scrollRoot) {
                    scrollRoot.scrollTop += anchorCard.card.getBoundingClientRect().top - oldTop;
                }
            }
            if (typeof onLoaded === 'function') onLoaded();
        }, (msg) => {
            if (token !== State.queryToken) return;
            State.loading = false;
            UIController.updateEmptyState();
            State.loadDirection = '';
            Toast.show(msg || I18nManager.t('album.load_failed'));
            if (typeof onLoaded === 'function') onLoaded();
        });
    },

    /**
     * 用途说明：清空当前列表并从指定媒体包含式锚点加载，用于尚未加载的年、月、日或字母跳转。
     * 入参说明：anchorPath (string) - 目标媒体完整路径；onLoaded (Function) - 数据渲染完成回调。
     * 返回值说明：无
     */
    loadAnchorPage(anchorPath, onLoaded) {
        if (!anchorPath) return;
        State.queryToken++;
        const token = State.queryToken;
        State.cursorPath = '';
        State.hasPrevious = true;
        State.items = [];
        State.total = 0;
        State.hasMore = true;
        State.loading = false;
        State.selected.clear();
        this.clearSelection();
        UIController.clearList();
        const scrollRoot = UIController.elements.list;
        if (scrollRoot) scrollRoot.scrollTop = 0;

        State.loading = true;
        State.loadDirection = 'anchor';
        UIController.updateEmptyState();
        API.fetchListByCursor({ anchor_path: anchorPath }, (data) => {
            if (token !== State.queryToken) return;
            const list = (data && data.list) || [];
            State.total = (data && data.total) || 0;
            State.items = list;
            if (list.length > 0) State.cursorPath = list[list.length - 1].file_path;
            State.hasMore = list.length > 0 && State.items.length < State.total;
            State.loading = false;
            UIController.appendItems(list);
            UIController.updateEmptyState();

            // 先串行补齐锚点之前的上一批，再定位目标，避免顶部哨兵并发插入旧数据打断滚动
            this.loadPreviousPage(() => {
                State.loadDirection = '';
                if (typeof onLoaded === 'function') onLoaded();
                this.maybeLoadMore();
            });
        }, (msg) => {
            if (token !== State.queryToken) return;
            State.loading = false;
            State.hasPrevious = false;
            UIController.updateEmptyState();
            State.loadDirection = '';
            Toast.show(msg || I18nManager.t('album.load_failed'));
        });
    },

    /**
     * 用途说明：当首屏内容不足或哨兵仍在视口内时继续加载，避免无限滚动停住。
     * 入参说明：无
     * 返回值说明：无
     */
    maybeLoadMore() {
        if (!State.hasMore || State.loading) return;
        const sentinel = UIController.elements.sentinel;
        if (!sentinel) return;
        const rect = sentinel.getBoundingClientRect();
        if (rect.top < window.innerHeight + 200) {
            this.loadNextPage();
        }
    },

    /**
     * 用途说明：删除后以剩余最后一条媒体路径为游标拉取后续数据，补齐分页空缺且不重复已有项。
     * 入参说明：无
     * 返回值说明：无
     */
    refillCurrentPage() {
        const token = State.queryToken;
        const cursorPath = State.items.length > 0 ? State.items[State.items.length - 1].file_path : '';
        API.fetchList(cursorPath, (data) => {
            if (token !== State.queryToken) return;
            const existing = new Set(State.items.map(item => item.file_path));
            const list = ((data && data.list) || []).filter(item => !existing.has(item.file_path));
            State.total = (data && data.total) || State.total;
            State.items = State.items.concat(list);
            if (list.length > 0) State.cursorPath = list[list.length - 1].file_path;
            if (State.items.length === 0) State.cursorPath = '';
            State.hasMore = list.length > 0 && State.items.length < State.total;
            UIController.appendItems(list);
            UIController.updateEmptyState();
            this.maybeLoadMore();
        }, (msg) => {
            console.error('Refill album page failed:', msg);
        });
    },

    /**
     * 用途说明：加载当前仓库的相册用户分类，并同步分类筛选下拉框；分类筛选值失效时重新加载列表。
     * 入参说明：onSuccess (Function|null) - 可选成功回调；silent (boolean) - 为 true 时失败不弹提示。
     * 返回值说明：无
     */
    loadUserCategories(onSuccess, silent) {
        /** @type {number} */
        const previousCategoryId = State.userCategoryId;
        API.listUserCategories((data) => {
            State.userCategories = (data && data.items) || [];
            UIController.renderCategoryFilter();
            if (previousCategoryId !== State.userCategoryId) this.loadFirstPage();
            if (typeof onSuccess === 'function') onSuccess();
        }, (message) => {
            if (!silent) Toast.show(message || I18nManager.t('album.category_load_failed'));
        });
    },

    /**
     * 用途说明：打开“加入分类”弹窗并加载分类列表，供多选操作栏调用。
     * 入参说明：paths (Array<string>) - 待设置分类的媒体路径列表。
     * 返回值说明：无
     */
    openCategoryAssign(paths) {
        if (!paths || paths.length === 0) return;
        UIController.showCategoryAssign(paths);
        this.loadCategoryAssignData();
    },

    /**
     * 用途说明：加载分类弹窗所需的用户分类列表，失败时在弹窗内展示错误与重试入口。
     * 入参说明：无
     * 返回值说明：无
     */
    loadCategoryAssignData() {
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        if (categoryState.paths.length === 0) return;
        /** @type {number} */
        const token = ++categoryState.requestToken;
        categoryState.loading = true;
        categoryState.saving = false;
        categoryState.errorMessage = '';
        UIController.renderCategoryAssign();
        API.listUserCategories((data) => {
            if (token !== categoryState.requestToken) return;
            State.userCategories = (data && data.items) || [];
            categoryState.loading = false;
            UIController.renderCategoryFilter();
            UIController.renderCategoryAssign();
        }, (message) => {
            if (token !== categoryState.requestToken) return;
            categoryState.loading = false;
            categoryState.errorMessage = message || I18nManager.t('album.category_load_failed');
            UIController.renderCategoryAssign();
        });
    },

    /**
     * 用途说明：保存弹窗中选择的分类，0 表示将选中媒体移出分类；成功后同步卡片数据并刷新列表。
     * 入参说明：无
     * 返回值说明：无
     */
    saveCategoryAssign() {
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        if (categoryState.paths.length === 0 || categoryState.loading
            || categoryState.saving || categoryState.errorMessage) return;
        /** @type {number} */
        const token = categoryState.requestToken;
        /** @type {Array<string>} */
        const paths = categoryState.paths.slice();
        /** @type {number} */
        const categoryId = categoryState.selectedId;
        categoryState.saving = true;
        UIController.renderCategoryAssign();
        API.assignUserCategory(paths, categoryId, (data) => {
            if (token !== categoryState.requestToken) return;
            categoryState.saving = false;
            /** @type {Object} */
            const result = data || {};
            /** @type {Array<string>} */
            const updatedPaths = Array.isArray(result.updated_paths) && result.updated_paths.length > 0
                ? result.updated_paths : paths;
            UIController.closeCategoryAssign();
            Toast.show(categoryId > 0
                ? I18nManager.t('album.category_assign_success', {
                    name: result.category_name || '',
                    count: Number(result.updated_count) || updatedPaths.length
                })
                : I18nManager.t('album.category_remove_success', {
                    count: Number(result.removed_count) || updatedPaths.length
                }));
            this.applyUserCategoryResult(updatedPaths, categoryId);
        }, (message) => {
            if (token !== categoryState.requestToken) return;
            categoryState.saving = false;
            UIController.renderCategoryAssign();
            Toast.show(message || I18nManager.t('album.category_assign_failed'));
        });
    },

    /**
     * 用途说明：在分类弹窗中新建分类，创建成功后自动选中并刷新分类列表。
     * 入参说明：无
     * 返回值说明：无
     */
    createCategoryFromModal() {
        if (!State.canManageCategories) return;
        /** @type {Object} */
        const categoryState = State.categoryAssign;
        if (categoryState.saving) return;
        /** @type {HTMLInputElement|null} */
        const input = UIController.elements.categoryNameInput;
        /** @type {string} */
        const name = input ? input.value.trim() : '';
        if (!name) {
            Toast.show(I18nManager.t('album.category_name_required'));
            return;
        }
        if (name.length > 30) {
            Toast.show(I18nManager.t('album.category_name_too_long'));
            return;
        }
        categoryState.saving = true;
        UIController.renderCategoryAssign();
        API.createUserCategory(name, (data) => {
            categoryState.saving = false;
            /** @type {Object} */
            const created = data || {};
            /** @type {number} */
            const createdId = Number(created.id) || 0;
            if (input) input.value = '';
            State.userCategories = State.userCategories.concat([{
                id: createdId,
                name: created.name || name,
                photo_count: Number(created.photo_count) || 0
            }]);
            categoryState.selectedId = createdId;
            UIController.renderCategoryFilter();
            UIController.renderCategoryAssign();
            Toast.show(I18nManager.t('album.category_create_success', { name: created.name || name }));
        }, (message) => {
            categoryState.saving = false;
            UIController.renderCategoryAssign();
            Toast.show(message || I18nManager.t('album.category_create_failed'));
        });
    },

    /**
     * 用途说明：分类保存成功后更新本地媒体分类，并在分类筛选生效时移除不再符合条件的卡片。
     * 入参说明：updatedPaths (Array<string>) - 已更新的媒体路径；categoryId (number) - 目标分类主键，0 表示移出分类。
     * 返回值说明：无
     */
    applyUserCategoryResult(updatedPaths, categoryId) {
        /** @type {Set<string>} */
        const updatedSet = new Set(updatedPaths);
        State.items.forEach(item => {
            if (updatedSet.has(item.file_path)) item.user_category_id = categoryId;
        });
        this.loadUserCategories(null, true);
        if (State.userCategoryId <= 0 || State.userCategoryId === categoryId) return;
        /** @type {number} */
        const removedCount = State.items.filter(item => updatedSet.has(item.file_path)).length;
        State.items = State.items.filter(item => !updatedSet.has(item.file_path));
        State.total = Math.max(0, State.total - removedCount);
        /** @type {Object|null} */
        const previewItem = MediaPreview.getCurrentItem();
        if (previewItem && updatedSet.has(previewItem.file_path)) UIController.closePreview();
        UIController.removeByPaths(updatedPaths);
        UIController.updateSelectionBar();
        UIController.loadAxis();
        if (State.hasMore) this.refillCurrentPage();
    },

    /**
     * 用途说明：收藏或取消收藏指定媒体，成功后同步卡片与预览按钮；仅显示收藏时移除取消收藏的卡片。
     * 入参说明：item (Object) - 媒体项；nextFavorite (boolean) - 可选目标状态，缺省时取反当前状态。
     * 返回值说明：无
     */
    toggleFavorite(item, nextFavorite) {
        if (!item || !item.file_path) return;
        /** @type {string} */
        const filePath = item.file_path;
        if (State.favoriteBusy.has(filePath)) return;
        /** @type {boolean} */
        const favorite = typeof nextFavorite === 'boolean' ? nextFavorite : !Boolean(item.is_favorite);
        State.favoriteBusy.add(filePath);
        API.toggleFavorite(filePath, favorite, (data) => {
            State.favoriteBusy.delete(filePath);
            /** @type {boolean} */
            const actual = data && typeof data.is_favorite === 'boolean' ? data.is_favorite : favorite;
            /** @type {Object} */
            const target = State.items.find(entry => entry.file_path === filePath) || item;
            target.is_favorite = actual;
            UIController.setCardFavorite(filePath, actual);
            MediaPreview.syncFavorite();
            Toast.show(I18nManager.t(actual ? 'album.favorite_added' : 'album.favorite_removed'));
            if (State.favoriteOnly && !actual) this.removeFavoriteItem(filePath);
        }, (message) => {
            State.favoriteBusy.delete(filePath);
            Toast.show(message || I18nManager.t('album.favorite_update_failed'));
        });
    },

    /**
     * 用途说明：在“仅显示收藏”筛选下移除已取消收藏的卡片，并补齐当前页。
     * 入参说明：filePath (string) - 已取消收藏的媒体路径。
     * 返回值说明：无
     */
    removeFavoriteItem(filePath) {
        if (!State.items.some(item => item.file_path === filePath)) return;
        State.items = State.items.filter(item => item.file_path !== filePath);
        State.total = Math.max(0, State.total - 1);
        /** @type {Object|null} */
        const previewItem = MediaPreview.getCurrentItem();
        if (previewItem && previewItem.file_path === filePath) UIController.closePreview();
        UIController.removeByPaths([filePath]);
        UIController.updateSelectionBar();
        UIController.loadAxis();
        if (State.hasMore) this.refillCurrentPage();
    },

    /**
     * 用途说明：切换单个文件的选中状态。
     * 入参说明：filePath (string) - 媒体路径；selected (boolean) - 是否选中。
     * 返回值说明：无
     */
    toggleSelection(filePath, selected) {
        if (selected) State.selected.add(filePath);
        else State.selected.delete(filePath);
        UIController.setCardSelected(filePath, selected);
        UIController.updateSelectionBar();
    },

    /**
     * 用途说明：清空所有选中项。
     * 入参说明：无
     * 返回值说明：无
     */
    clearSelection() {
        const paths = Array.from(State.selected);
        State.selected.clear();
        paths.forEach(filePath => UIController.setCardSelected(filePath, false));
        UIController.updateSelectionBar();
    },

    /**
     * 用途说明：通过全站统一入口请求单个媒体缩略图，并等待异步队列完成。
     * 入参说明：filePath (string) - 媒体路径。
     * 返回值说明：无
     */
    enqueueThumbnail(filePath) {
        ThumbnailQueue.enqueue(filePath, (thumbnailPath) => {
            if (thumbnailPath) UIController.applyThumbnail(filePath, thumbnailPath);
            else UIController.markThumbnailFailed(filePath);
        }, () => UIController.markThumbnailFailed(filePath), { watch: true });
    },

    /**
     * 用途说明：下载指定文件（单项立即下载，多项按顺序依次触发）。
     * 入参说明：filePaths (Array<string>) - 文件路径列表。
     * 返回值说明：无
     */
    downloadFiles(filePaths) {
        if (!filePaths || filePaths.length === 0) return;
        filePaths.forEach((filePath, index) => {
            setTimeout(() => {
                const anchor = document.createElement('a');
                anchor.href = AlbumBrowseRequest.buildDownloadUrl(filePath);
                anchor.download = '';
                document.body.appendChild(anchor);
                anchor.click();
                document.body.removeChild(anchor);
            }, index * 300);
        });
    },

    /**
     * 用途说明：删除（移入回收站）指定文件，执行前二次确认。
     * 入参说明：
     *   filePaths (Array<string>) - 文件路径列表。
     *   fromPreview (boolean) - 是否来自预览弹窗（删除后关闭预览）。
     * 返回值说明：无
     */
    deleteFiles(filePaths, fromPreview) {
        if (State.repoPermission !== 'admin') return;
        if (!filePaths || filePaths.length === 0) return;
        // 收藏保护：当前用户已收藏的媒体需先取消收藏，才允许删除
        const favoritePaths = new Set(
            State.items.filter(item => item && item.is_favorite).map(item => item.file_path)
        );
        if (filePaths.some(path => favoritePaths.has(path))) {
            Toast.show(I18nManager.t('album.delete_favorite_blocked'));
            return;
        }
        const message = filePaths.length > 1
            ? I18nManager.t('album.delete_confirm_msg', { count: filePaths.length })
            : I18nManager.t('album.delete_single_confirm_msg');

        UIComponents.showConfirmModal({
            title: I18nManager.t('album.delete_confirm_title'),
            message: message,
            confirmText: I18nManager.t('common.confirm'),
            onConfirm: () => {
                API.deleteFiles(filePaths, () => {
                    State.items = State.items.filter(item => !filePaths.includes(item.file_path));
                    State.total = Math.max(0, State.total - filePaths.length);
                    UIController.removeByPaths(filePaths);
                    UIController.updateSelectionBar();
                    if (fromPreview) {
                        UIController.closePreview();
                    }
                    Toast.show(I18nManager.t('album.delete_success'));
                    UIController.loadAxis();
                    // 删除后重新拉取当前页，补齐因位置前移产生的空缺，避免翻页漏图
                    if (State.hasMore) this.refillCurrentPage();
                }, (msg) => {
                    Toast.show(msg || I18nManager.t('album.delete_failed'));
                });
            }
        });
    }
};

document.addEventListener('DOMContentLoaded', () => App.init());