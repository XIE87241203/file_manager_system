/**
 * 用途说明：相册设置页逻辑，负责缩略图设置、新增文件自动生成缩略图、缩略图管理、人物相似度与人脸识别任务的状态和操作。
 * 模块划分：State（状态）、UIController（DOM 操作）、API（接口封装）、App（入口）。
 */

// --- 状态管理 ---
const State = {
    configuredDir: '',
    effectiveDir: '',
    thumbnailSize: 256,
    autoThumbnailGeneration: false,
    canManageThumbnails: false,
    autoFaceRecognition: false,
    faceSimilarityThreshold: 0.55,
    thumbnailSizeOptions: [128, 256, 512, 1024, 2048],
    thumbnailUsage: {
        status: 'idle', // idle 初始 / loading 统计中 / success 统计完成 / failed 统计失败
        sizeBytes: 0,
        requestToken: 0 // 请求代次，避免路径切换后的旧统计结果覆盖新结果
    },
    saving: false,
    // 手动扫描缺失缩略图的请求状态，仅扫描期间禁用按钮，生成进度由当前任务面板展示
    thumbnailGeneration: {
        busy: false
    },
    // 清空缩略图请求状态，避免重复提交破坏性操作
    thumbnailClear: {
        busy: false
    },
    // 缩略图同步任务状态（由系统设置迁入）
    thumbnailSync: {
        timer: null,
        widget: null,
        status: 'idle' // 记录同步任务的内部状态，初始为 idle
    },
    // 人脸识别独立轮询，避免与缩略图同步状态互相覆盖
    faceRecognition: {
        timer: null,
        status: 'idle',
        paused: false,
        pending: 0,
        remaining: 0,
        canManage: false,
        busy: false,
        lastStatus: null
    },
    // 相册用户分类管理：仅系统管理员或仓库管理员可增删改
    categoryManage: {
        items: [],
        loading: false,
        busy: false,
        canManage: false
    }
};

// --- API 封装 ---
const API = {
    /**
     * 用途说明：读取相册设置。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getSettings(onSuccess, onError) {
        AlbumSettingRequest.getSettings(onSuccess, onError);
    },

    /**
     * 用途说明：获取当前缩略图目录占用大小。
     * 入参说明：onSuccess (Function) - 成功回调，参数为 {size_bytes}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getThumbnailUsage(onSuccess, onError) {
        AlbumSettingRequest.getThumbnailUsage(onSuccess, onError);
    },

    /**
     * 用途说明：保存相册设置。
     * 入参说明：thumbnailDir (string) - 缩略图路径；thumbnailSize (number) - 缩略图最大边长；
     *           autoThumbnailGeneration (boolean|null) - 新增文件自动生成缩略图开关；
     *           autoFaceRecognition (boolean|null) - 自动识别新增图片开关；
     *           faceSimilarityThreshold (number|null) - 人物自动匹配相似度；
     *           onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    saveSettings(thumbnailDir, thumbnailSize, autoThumbnailGeneration, autoFaceRecognition,
                 faceSimilarityThreshold, onSuccess, onError) {
        AlbumSettingRequest.updateSettings(
            thumbnailDir, thumbnailSize, autoThumbnailGeneration, autoFaceRecognition,
            faceSimilarityThreshold, onSuccess, onError
        );
    },

    /**
     * 用途说明：扫描当前仓库缺少缩略图的图片和视频并加入生成队列。
     * 入参说明：onSuccess (Function) - 成功回调，参数为后端响应；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    generateMissingThumbnails(onSuccess, onError) {
        AlbumSettingRequest.generateMissingThumbnails(onSuccess, onError);
    },

    /**
     * 用途说明：停止缩略图生成队列并清空全部已生成的缩略图。
     * 入参说明：onSuccess (Function) - 成功回调，参数为后端响应；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    clearThumbnails(onSuccess, onError) {
        AlbumSettingRequest.clearThumbnails(onSuccess, onError);
    },

    /**
     * 用途说明：启动缩略图物理同步任务。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    startThumbnailSync(onSuccess, onError) {
        AlbumSettingRequest.startThumbnailSync(onSuccess, onError);
    },

    /**
     * 用途说明：停止缩略图物理同步任务。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    stopThumbnailSync(onSuccess, onError) {
        AlbumSettingRequest.stopThumbnailSync(onSuccess, onError);
    },

    /**
     * 用途说明：获取缩略图物理同步任务进度。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getThumbnailSyncProgress(onSuccess, onError) {
        AlbumSettingRequest.getThumbnailSyncProgress(onSuccess, onError);
    },

    /**
     * 用途说明：读取当前用户信息。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCurrentUser(onSuccess, onError) {
        AlbumSettingRequest.getCurrentUser(onSuccess, onError);
    },

    /**
     * 用途说明：读取人脸识别状态。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getFaceStatus(onSuccess, onError) {
        AlbumSettingRequest.getFaceStatus(onSuccess, onError);
    },

    /**
     * 用途说明：启动人脸识别。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    startFaceRecognition(onSuccess, onError) {
        AlbumSettingRequest.startFaceRecognition(onSuccess, onError);
    },

    /**
     * 用途说明：暂停人脸识别，保留队列与已处理数据。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    pauseFaceRecognition(onSuccess, onError) {
        AlbumSettingRequest.pauseFaceRecognition(onSuccess, onError);
    },

    /**
     * 用途说明：停止人脸识别。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    stopFaceRecognition(onSuccess, onError) {
        AlbumSettingRequest.stopFaceRecognition(onSuccess, onError);
    },

    /**
     * 用途说明：停止识别并清除人脸数据。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    clearFaceRecognitionData(onSuccess, onError) {
        AlbumSettingRequest.clearFaceRecognitionData(onSuccess, onError);
    },

    /**
     * 用途说明：获取当前仓库的全部相册用户分类及分类媒体数量。
     * 入参说明：onSuccess (Function) - 成功回调，参数为 {items}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    listUserCategories(onSuccess, onError) {
        AlbumSettingRequest.listUserCategories(onSuccess, onError);
    },

    /**
     * 用途说明：新增相册用户分类。
     * 入参说明：name (string) - 分类名称；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    createUserCategory(name, onSuccess, onError) {
        AlbumSettingRequest.createUserCategory(name, onSuccess, onError);
    },

    /**
     * 用途说明：重命名相册用户分类。
     * 入参说明：categoryId (number) - 分类主键；name (string) - 新名称；
     *           onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    renameUserCategory(categoryId, name, onSuccess, onError) {
        AlbumSettingRequest.renameUserCategory(categoryId, name, onSuccess, onError);
    },

    /**
     * 用途说明：删除相册用户分类及其媒体归属，不删除媒体文件与收藏。
     * 入参说明：categoryId (number) - 分类主键；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    deleteUserCategory(categoryId, onSuccess, onError) {
        AlbumSettingRequest.deleteUserCategory(categoryId, onSuccess, onError);
    }
};

// --- UI 控制模块 ---
const UIController = {
    elements: {},

    /**
     * 用途说明：初始化多语言与顶部栏，并缓存 DOM 元素。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        I18nManager.init();
        I18nManager.render();

        HeaderToolbar.init({
            title: I18nManager.t('album.setting_title'),
            backCallback: () => window.history.back(),
            showBack: true,
            menuIcon: '/common/themes/light/icons/save_icon.svg',
            menuCallback: () => App.saveSettings()
        });
        // 顶部栏生成后挂载统一当前任务入口，便于在本页查看缩略图队列剩余数量
        CurrentTasksApp.start();

        this.elements = {
            dirInput: document.getElementById('thumbnail-dir-input'),
            sizeSelect: document.getElementById('thumbnail-size-select'),
            autoThumbnailCheckbox: document.getElementById('auto-thumbnail-generation'),
            effectiveValue: document.getElementById('thumbnail-dir-effective'),
            thumbnailUsageValue: document.getElementById('thumbnail-usage-value'),
            generateThumbnailsBtn: document.getElementById('btn-generate-thumbnails'),
            generateThumbnailsLabel: document.getElementById('generate-thumbnails-label'),
            clearThumbnailsBtn: document.getElementById('btn-clear-thumbnails'),
            clearThumbnailsLabel: document.getElementById('clear-thumbnails-label'),
            faceCard: document.getElementById('face-recognition-card'),
            autoFaceCheckbox: document.getElementById('auto-face-recognition'),
            faceSimilarityInput: document.getElementById('face-similarity-threshold'),
            faceStatusText: document.getElementById('face-status-text'),
            faceRemainingCount: document.getElementById('face-remaining-count'),
            faceSavedCount: document.getElementById('face-saved-count'),
            faceStartBtn: document.getElementById('btn-face-start'),
            facePauseBtn: document.getElementById('btn-face-pause'),
            faceStopBtn: document.getElementById('btn-face-stop'),
            faceClearBtn: document.getElementById('btn-face-clear'),
            categoryCard: document.getElementById('album-category-card'),
            categoryNameInput: document.getElementById('album-category-admin-name'),
            categoryAddBtn: document.getElementById('album-category-admin-add'),
            categoryList: document.getElementById('album-category-admin-list'),
            categoryEmpty: document.getElementById('album-category-admin-empty')
        };
        this.renderThumbnailSizeOptions();
        document.addEventListener('appearance:languagechange', () => {
            this.renderThumbnailUsage();
            this.renderThumbnailActionButtons();
            this.renderCategoryList();
        });
    },

    /**
     * 用途说明：回填设置数据到界面。
     * 入参说明：data (Object) - {thumbnail_dir, thumbnail_dir_effective, thumbnail_size, auto_thumbnail_generation, auto_face_recognition, face_similarity_threshold}。
     * 返回值说明：无
     */
    renderSettings(data) {
        if (!data) return;
        State.configuredDir = data.thumbnail_dir || '';
        State.effectiveDir = data.thumbnail_dir_effective || '';
        State.thumbnailSize = Number(data.thumbnail_size);
        State.autoThumbnailGeneration = data.auto_thumbnail_generation === true;
        State.autoFaceRecognition = data.auto_face_recognition === true;
        State.faceSimilarityThreshold = Number(data.face_similarity_threshold);
        if (!Number.isInteger(State.thumbnailSize) || State.thumbnailSize <= 0) {
            State.thumbnailSize = 256;
        }
        if (!Number.isFinite(State.faceSimilarityThreshold)
            || State.faceSimilarityThreshold < 0.10 || State.faceSimilarityThreshold > 1.00) {
            State.faceSimilarityThreshold = 0.55;
        }
        if (this.elements.dirInput) this.elements.dirInput.value = State.configuredDir;
        if (this.elements.effectiveValue) this.elements.effectiveValue.textContent = State.effectiveDir || '--';
        if (this.elements.autoThumbnailCheckbox) {
            this.elements.autoThumbnailCheckbox.checked = State.autoThumbnailGeneration;
            this.elements.autoThumbnailCheckbox.disabled = !State.canManageThumbnails || State.saving;
        }
        if (this.elements.autoFaceCheckbox) {
            this.elements.autoFaceCheckbox.checked = State.autoFaceRecognition;
            this.elements.autoFaceCheckbox.disabled = !State.faceRecognition.canManage || State.saving;
        }
        if (this.elements.faceSimilarityInput) {
            this.elements.faceSimilarityInput.value = String(State.faceSimilarityThreshold);
            this.elements.faceSimilarityInput.disabled = !State.faceRecognition.canManage || State.saving;
        }
        this.renderThumbnailSizeOptions();
    },

    /**
     * 用途说明：记录缩略图占用统计状态，并在状态变化后刷新页面显示。
     * 入参说明：status (string) - idle/loading/success/failed；sizeBytes (number) - 统计成功时的总字节数。
     * 返回值说明：无
     */
    setThumbnailUsageStatus(status, sizeBytes = 0) {
        State.thumbnailUsage.status = status;
        State.thumbnailUsage.sizeBytes = Number(sizeBytes) || 0;
        this.renderThumbnailUsage();
    },

    /**
     * 用途说明：按当前统计状态与语言渲染缩略图占用大小。
     * 入参说明：无
     * 返回值说明：无
     */
    renderThumbnailUsage() {
        if (!this.elements.thumbnailUsageValue) return;
        let text = '--';
        if (State.thumbnailUsage.status === 'loading') {
            text = I18nManager.t('album.thumbnail_usage_loading');
        } else if (State.thumbnailUsage.status === 'success') {
            text = CommonUtils.formatFileSize(State.thumbnailUsage.sizeBytes);
        } else if (State.thumbnailUsage.status === 'failed') {
            text = I18nManager.t('album.thumbnail_usage_failed');
        }
        this.elements.thumbnailUsageValue.textContent = text;
    },

    /**
     * 用途说明：生成缩略图分辨率选项，并保留旧配置中不在预设列表内的有效尺寸。
     * 入参说明：无
     * 返回值说明：无
     */
    renderThumbnailSizeOptions() {
        const select = this.elements.sizeSelect;
        if (!select) return;
        const sizes = State.thumbnailSizeOptions.slice();
        if (!sizes.includes(State.thumbnailSize)) sizes.push(State.thumbnailSize);
        sizes.sort((a, b) => a - b);
        select.innerHTML = '';
        sizes.forEach(size => {
            const option = document.createElement('option');
            option.value = String(size);
            option.textContent = I18nManager.t('album.thumbnail_size_option', { size });
            select.appendChild(option);
        });
        select.value = String(State.thumbnailSize);
    },

    /**
     * 用途说明：设置保存状态，避免重复提交。
     * 入参说明：saving (boolean) - 是否保存中。
     * 返回值说明：无
     */
    setSaving(saving) {
        State.saving = saving;
        if (this.elements.autoThumbnailCheckbox) {
            this.elements.autoThumbnailCheckbox.disabled = saving || !State.canManageThumbnails;
        }
        if (this.elements.autoFaceCheckbox) {
            this.elements.autoFaceCheckbox.disabled = saving || !State.faceRecognition.canManage;
        }
        if (this.elements.faceSimilarityInput) {
            this.elements.faceSimilarityInput.disabled = saving || !State.faceRecognition.canManage;
        }
        this.renderThumbnailActionButtons();
    },

    /**
     * 用途说明：根据权限与请求状态刷新生成、清空缩略图按钮的文案和可用状态。
     * 入参说明：无。
     * 返回值说明：无。
     */
    renderThumbnailActionButtons() {
        const generateButton = this.elements.generateThumbnailsBtn;
        if (generateButton) {
            generateButton.disabled = !State.canManageThumbnails || State.saving
                || State.thumbnailGeneration.busy || State.thumbnailClear.busy;
        }
        if (this.elements.generateThumbnailsLabel) {
            this.elements.generateThumbnailsLabel.textContent = I18nManager.t(
                State.thumbnailGeneration.busy
                    ? 'album.generate_thumbnails_scanning'
                    : 'album.generate_thumbnails_button'
            );
        }

        const clearButton = this.elements.clearThumbnailsBtn;
        if (clearButton) {
            clearButton.disabled = !State.canManageThumbnails || State.saving
                || State.thumbnailGeneration.busy || State.thumbnailClear.busy;
        }
        if (this.elements.clearThumbnailsLabel) {
            this.elements.clearThumbnailsLabel.textContent = I18nManager.t(
                State.thumbnailClear.busy
                    ? 'album.clear_thumbnails_clearing'
                    : 'album.clear_thumbnails_button'
            );
        }
    },

    /**
     * 用途说明：记录缺失缩略图扫描请求状态，防止重复提交。
     * 入参说明：busy (boolean) - 是否正在扫描并入队。
     * 返回值说明：无。
     */
    setThumbnailGenerationBusy(busy) {
        State.thumbnailGeneration.busy = busy;
        this.renderThumbnailActionButtons();
    },

    /**
     * 用途说明：记录清空缩略图请求状态，防止重复提交。
     * 入参说明：busy (boolean) - 是否正在清空缩略图。
     * 返回值说明：无。
     */
    setThumbnailClearBusy(busy) {
        State.thumbnailClear.busy = busy;
        this.renderThumbnailActionButtons();
    },

    /**
     * 用途说明：初始化缩略图同步按钮组件。
     * 入参说明：无
     * 返回值说明：无
     */
    initThumbnailSyncButton() {
        const container = document.getElementById('sync-thumbnail-btn-container');
        if (!container) return;

        State.thumbnailSync.widget = ProgressButtonWidget.create({
            normalText: I18nManager.t('album.sync_thumb'),
            stopText: I18nManager.t('common.cancel'),
            defaultBgColor: 'var(--color-primary-bootstrap)',
            onStart: () => App.handleStartThumbnailSync(),
            onStop: () => App.handleStopThumbnailSync()
        });

        container.appendChild(State.thumbnailSync.widget.getElement());
    },

    /**
     * 用途说明：根据当前用户是否为系统管理员显示或隐藏人脸识别卡片。
     * 入参说明：canManage (boolean) - 当前用户是否为系统管理员。
     * 返回值说明：无
     */
    applyFacePermission(canManage) {
        State.faceRecognition.canManage = canManage;
        if (this.elements.faceCard) {
            this.elements.faceCard.classList.toggle('hidden', !canManage);
        }
        if (this.elements.autoFaceCheckbox) {
            this.elements.autoFaceCheckbox.disabled = !canManage || State.saving;
        }
        if (this.elements.faceSimilarityInput) {
            this.elements.faceSimilarityInput.disabled = !canManage || State.saving;
        }
        if (State.faceRecognition.lastStatus) this.renderFaceStatus(State.faceRecognition.lastStatus);
    },

    /**
     * 用途说明：根据当前仓库管理员权限启用或禁用新增文件自动生成缩略图开关。
     * 入参说明：canManage (boolean) - 当前用户是否为系统管理员或当前仓库管理员。
     * 返回值说明：无
     */
    applyThumbnailPermission(canManage) {
        State.canManageThumbnails = canManage;
        if (this.elements.autoThumbnailCheckbox) {
            this.elements.autoThumbnailCheckbox.disabled = !canManage || State.saving;
        }
        this.renderThumbnailActionButtons();
    },

    /**
     * 用途说明：按分类管理权限显示或隐藏分类管理卡片，并同步新增控件可用状态。
     * 入参说明：canManage (boolean) - 当前用户是否可管理分类（系统管理员或仓库管理员）。
     * 返回值说明：无
     */
    applyCategoryPermission(canManage) {
        State.categoryManage.canManage = canManage;
        if (this.elements.categoryCard) {
            this.elements.categoryCard.classList.toggle('hidden', !canManage);
        }
        this.renderCategoryList();
    },

    /**
     * 用途说明：设置分类管理请求的忙碌状态，防止重复提交。
     * 入参说明：busy (boolean) - 是否正在提交。
     * 返回值说明：无
     */
    setCategoryBusy(busy) {
        State.categoryManage.busy = busy;
        this.renderCategoryList();
    },

    /**
     * 用途说明：渲染分类列表，分类名称后附带当前媒体数量（如“家人(78)”）、空状态与新增控件可用状态。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCategoryList() {
        const list = this.elements.categoryList;
        if (!list) return;
        const { items, loading, busy, canManage } = State.categoryManage;
        const fragment = document.createDocumentFragment();
        items.forEach(category => {
            const row = document.createElement('div');
            row.className = 'album-category-admin-row';

            const info = document.createElement('div');
            info.className = 'album-category-admin-info';
            const name = document.createElement('span');
            name.className = 'album-category-admin-name';
            // 数量直接拼在分类名后，避免名称与数量被布局拆开
            name.textContent = `${category.name}(${Number(category.photo_count) || 0})`;
            info.appendChild(name);
            row.appendChild(info);

            const actions = document.createElement('div');
            actions.className = 'album-category-admin-actions';
            const renameBtn = document.createElement('button');
            renameBtn.type = 'button';
            renameBtn.className = 'btn-secondary-large';
            renameBtn.textContent = I18nManager.t('album.category_rename');
            renameBtn.disabled = !canManage || loading || busy;
            renameBtn.onclick = () => App.renameCategory(category);
            actions.appendChild(renameBtn);

            const deleteBtn = document.createElement('button');
            deleteBtn.type = 'button';
            deleteBtn.className = 'btn-danger-large';
            deleteBtn.textContent = I18nManager.t('album.category_delete');
            deleteBtn.disabled = !canManage || loading || busy;
            deleteBtn.onclick = () => App.confirmDeleteCategory(category);
            actions.appendChild(deleteBtn);
            row.appendChild(actions);

            fragment.appendChild(row);
        });
        list.replaceChildren(fragment);
        if (this.elements.categoryEmpty) {
            this.elements.categoryEmpty.classList.toggle('hidden', loading || items.length > 0);
        }
        if (this.elements.categoryNameInput) {
            this.elements.categoryNameInput.disabled = !canManage || loading || busy;
        }
        if (this.elements.categoryAddBtn) {
            this.elements.categoryAddBtn.disabled = !canManage || loading || busy;
        }
    },

    /**
     * 用途说明：渲染人脸任务状态、剩余数量、已保存人脸数量和按钮可用状态。
     * 入参说明：data (Object) - 后端 FaceTaskStatusResult。
     * 返回值说明：无
     */
    renderFaceStatus(data) {
        if (!data) return;
        State.faceRecognition.lastStatus = data;
        State.faceRecognition.status = data.status || 'idle';
        State.faceRecognition.paused = data.paused === true || data.status === ProgressStatus.PAUSED;
        State.faceRecognition.pending = Number(data.pending) || 0;
        State.faceRecognition.remaining = Number(data.queued ?? data.remaining) || 0;

        let statusText = data.message || '--';
        const currentRepoId = typeof RepoContext !== 'undefined' ? RepoContext.get() : data.repo_id;
        const runningOtherRepo = Boolean(data.running && data.active_repo_id
            && Number(data.active_repo_id) !== Number(currentRepoId));
        if (runningOtherRepo) {
            statusText = I18nManager.t('album.face_running_other_repo', { id: data.active_repo_id });
        }
        if (this.elements.faceStatusText) this.elements.faceStatusText.textContent = statusText;
        if (this.elements.faceRemainingCount) {
            this.elements.faceRemainingCount.textContent = String(State.faceRecognition.remaining);
        }
        if (this.elements.faceSavedCount) {
            this.elements.faceSavedCount.textContent = String(Number(data.faces) || 0);
        }

        const running = Boolean(data.running);
        const runningCurrentRepo = running && !runningOtherRepo;
        const paused = State.faceRecognition.paused;
        const busy = State.faceRecognition.busy;
        const canManage = State.faceRecognition.canManage;
        if (this.elements.faceStartBtn) {
            this.elements.faceStartBtn.disabled = !canManage || busy || runningOtherRepo
                || (runningCurrentRepo && !paused)
                || (!running && State.faceRecognition.remaining <= 0
                    && State.faceRecognition.pending <= 0);
        }
        if (this.elements.facePauseBtn) {
            this.elements.facePauseBtn.disabled = !canManage || busy || !runningCurrentRepo || paused;
        }
        if (this.elements.faceStopBtn) {
            this.elements.faceStopBtn.disabled = !canManage || busy || runningOtherRepo
                || (!running && State.faceRecognition.remaining <= 0);
        }
        if (this.elements.faceClearBtn) {
            this.elements.faceClearBtn.disabled = !canManage || busy || runningOtherRepo;
        }
    },

    /**
     * 用途说明：设置人脸操作请求的忙碌状态，防止重复点击。
     * 入参说明：busy (boolean) - 是否正在请求后端。
     * 返回值说明：无
     */
    setFaceBusy(busy) {
        State.faceRecognition.busy = busy;
        if (State.faceRecognition.lastStatus) this.renderFaceStatus(State.faceRecognition.lastStatus);
    }
};

// --- 应用逻辑主入口 ---
const App = {
    /**
     * 用途说明：初始化页面并加载当前设置。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        UIController.init();
        UIController.initThumbnailSyncButton();
        this.bindEvents();
        this.loadSettings();
        this.loadThumbnailUsage();
        // 初始化时检查一次同步任务状态，并按权限加载人脸任务状态
        this.syncThumbnailProgress();
        this.loadCurrentUser();
    },

    /**
     * 用途说明：绑定缩略图管理与人脸识别操作事件；保存由顶部工具栏菜单触发。
     * 入参说明：无
     * 返回值说明：无
     */
    bindEvents() {
        if (UIController.elements.generateThumbnailsBtn) {
            UIController.elements.generateThumbnailsBtn.onclick = () => this.handleGenerateThumbnails();
        }
        if (UIController.elements.clearThumbnailsBtn) {
            UIController.elements.clearThumbnailsBtn.onclick = () => this.confirmClearThumbnails();
        }
        if (UIController.elements.faceStartBtn) {
            UIController.elements.faceStartBtn.onclick = () => this.handleStartFaceRecognition();
        }
        if (UIController.elements.facePauseBtn) {
            UIController.elements.facePauseBtn.onclick = () => this.handlePauseFaceRecognition();
        }
        if (UIController.elements.faceStopBtn) {
            UIController.elements.faceStopBtn.onclick = () => this.handleStopFaceRecognition();
        }
        if (UIController.elements.faceClearBtn) {
            UIController.elements.faceClearBtn.onclick = () => this.confirmClearFaceData();
        }
        if (UIController.elements.categoryAddBtn) {
            UIController.elements.categoryAddBtn.onclick = () => this.createCategory();
        }
        if (UIController.elements.categoryNameInput) {
            UIController.elements.categoryNameInput.onkeydown = (event) => {
                if (event.key === 'Enter') {
                    event.preventDefault();
                    this.createCategory();
                }
            };
        }
    },

    /**
     * 用途说明：加载相册设置。
     * 入参说明：无
     * 返回值说明：无
     */
    loadSettings() {
        API.getSettings((data) => {
            UIController.renderSettings(data);
        }, (msg) => {
            Toast.show(msg || I18nManager.t('album.settings_load_failed'));
        });
    },

    /**
     * 用途说明：异步获取并显示缩略图目录占用大小，并以请求代次丢弃过期的统计结果。
     * 入参说明：无
     * 返回值说明：无
     */
    loadThumbnailUsage() {
        const requestToken = ++State.thumbnailUsage.requestToken;
        UIController.setThumbnailUsageStatus('loading');
        API.getThumbnailUsage((data) => {
            if (requestToken !== State.thumbnailUsage.requestToken) return;
            UIController.setThumbnailUsageStatus('success', Number(data && data.size_bytes) || 0);
        }, (msg) => {
            if (requestToken !== State.thumbnailUsage.requestToken) return;
            UIController.setThumbnailUsageStatus('failed');
            console.error(I18nManager.t('album.thumbnail_usage_load_failed'), msg);
        });
    },

    /**
     * 用途说明：校验并保存缩略图存储路径、最大边长、新增文件自动生成缩略图、自动人脸识别开关与人物相似度。
     * 入参说明：无
     * 返回值说明：无
     */
    saveSettings() {
        if (State.saving) return;
        const input = UIController.elements.dirInput;
        const sizeSelect = UIController.elements.sizeSelect;
        const value = (input ? input.value : '').trim();
        const thumbnailSize = Number(sizeSelect ? sizeSelect.value : State.thumbnailSize);
        if (!value) {
            Toast.show(I18nManager.t('album.path_required'));
            return;
        }
        if (!Number.isInteger(thumbnailSize) || thumbnailSize <= 0) {
            Toast.show(I18nManager.t('album.thumbnail_size_invalid'));
            return;
        }
        const faceSimilarityThreshold = State.faceRecognition.canManage
            ? Number(UIController.elements.faceSimilarityInput
                ? UIController.elements.faceSimilarityInput.value : State.faceSimilarityThreshold)
            : null;
        if (faceSimilarityThreshold !== null
            && (!Number.isFinite(faceSimilarityThreshold)
                || faceSimilarityThreshold < 0.10 || faceSimilarityThreshold > 1.00)) {
            Toast.show(I18nManager.t('album.face_similarity_invalid'));
            return;
        }

        UIController.setSaving(true);
        const autoThumbnailGeneration = State.canManageThumbnails
            ? Boolean(UIController.elements.autoThumbnailCheckbox && UIController.elements.autoThumbnailCheckbox.checked)
            : null;
        const autoFaceRecognition = State.faceRecognition.canManage
            ? Boolean(UIController.elements.autoFaceCheckbox && UIController.elements.autoFaceCheckbox.checked)
            : null;
        API.saveSettings(value, thumbnailSize, autoThumbnailGeneration, autoFaceRecognition,
            faceSimilarityThreshold, (data) => {
                UIController.setSaving(false);
                UIController.renderSettings(data);
                this.loadThumbnailUsage();
                Toast.show(I18nManager.t('album.save_success'));
            }, (msg) => {
                UIController.setSaving(false);
                Toast.show(msg || I18nManager.t('album.save_failed'));
            });
    },

    /**
     * 用途说明：请求后端扫描当前仓库缺失缩略图的图片和视频，并立即刷新当前任务面板。
     * 入参说明：无。
     * 返回值说明：无。
     */
    handleGenerateThumbnails() {
        if (!State.canManageThumbnails || State.saving || State.thumbnailGeneration.busy
            || State.thumbnailClear.busy) return;
        UIController.setThumbnailGenerationBusy(true);
        API.generateMissingThumbnails((response) => {
            UIController.setThumbnailGenerationBusy(false);
            Toast.show(response.message || I18nManager.t('common.success'));
            CurrentTasksApp.refresh();
        }, (msg) => {
            UIController.setThumbnailGenerationBusy(false);
            Toast.show(msg || I18nManager.t('album.generate_thumbnails_failed'));
        });
    },

    /**
     * 用途说明：清空缩略图前二次确认，明确提示会停止生成队列且不影响原始媒体文件。
     * 入参说明：无。
     * 返回值说明：无。
     */
    confirmClearThumbnails() {
        if (!State.canManageThumbnails || State.saving || State.thumbnailGeneration.busy
            || State.thumbnailClear.busy) return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('album.clear_thumbnails_confirm_title'),
            message: I18nManager.t('album.clear_thumbnails_confirm_msg'),
            confirmText: I18nManager.t('album.clear_thumbnails_button'),
            onConfirm: () => this.runClearThumbnails()
        });
    },

    /**
     * 用途说明：请求后端停止缩略图生成队列并清空缩略图，完成后刷新占用与当前任务。
     * 入参说明：无。
     * 返回值说明：无。
     */
    runClearThumbnails() {
        if (!State.canManageThumbnails || State.saving || State.thumbnailGeneration.busy
            || State.thumbnailClear.busy) return;
        UIController.setThumbnailClearBusy(true);
        API.clearThumbnails((response) => {
            UIController.setThumbnailClearBusy(false);
            Toast.show(response.message || I18nManager.t('album.clear_thumbnails_success'));
            this.loadThumbnailUsage();
            CurrentTasksApp.refresh();
        }, (msg) => {
            UIController.setThumbnailClearBusy(false);
            Toast.show(msg || I18nManager.t('album.clear_thumbnails_failed'));
        });
    },

    /**
     * 用途说明：触发后端执行缩略图同步清理任务。
     * 入参说明：无
     * 返回值说明：无
     */
    handleStartThumbnailSync() {
        API.startThumbnailSync(
            () => {
                Toast.show(I18nManager.t('common.success'));
                this.syncThumbnailProgress();
            },
            (msg) => {
                Toast.show(I18nManager.t('common.error') + ': ' + msg);
            }
        );
    },

    /**
     * 用途说明：触发后端停止当前正在进行的缩略图同步任务。
     * 入参说明：无
     * 返回值说明：无
     */
    handleStopThumbnailSync() {
        API.stopThumbnailSync(
            () => {
                Toast.show(I18nManager.t('common.success'));
            },
            (msg) => {
                Toast.show(I18nManager.t('common.error') + ': ' + msg);
            }
        );
    },

    /**
     * 用途说明：读取当前用户身份，按仓库权限控制缩略图自动生成开关，并仅为系统管理员加载人脸任务。
     * 入参说明：无
     * 返回值说明：无
     */
    loadCurrentUser() {
        API.getCurrentUser((data) => {
            const canManageThumbnails = data.is_admin === true || data.repo_permission === 'admin';
            UIController.applyThumbnailPermission(canManageThumbnails);
            UIController.applyFacePermission(data.is_admin === true);
            UIController.applyCategoryPermission(canManageThumbnails);
            if (State.categoryManage.canManage) this.loadCategories();
            if (State.faceRecognition.canManage) this.refreshFaceStatus();
        }, (msg) => {
            UIController.applyThumbnailPermission(false);
            UIController.applyFacePermission(false);
            UIController.applyCategoryPermission(false);
            Toast.show(msg || I18nManager.t('common.error'));
        });
    },

    /**
     * 用途说明：加载当前仓库的相册用户分类并刷新分类管理列表。
     * 入参说明：无
     * 返回值说明：无
     */
    loadCategories() {
        if (!State.categoryManage.canManage) return;
        State.categoryManage.loading = true;
        UIController.renderCategoryList();
        API.listUserCategories((data) => {
            State.categoryManage.loading = false;
            State.categoryManage.items = (data && data.items) || [];
            UIController.renderCategoryList();
        }, (msg) => {
            State.categoryManage.loading = false;
            UIController.renderCategoryList();
            Toast.show(msg || I18nManager.t('album.category_load_failed'));
        });
    },

    /**
     * 用途说明：校验并新增分类，成功后清空输入框并刷新分类列表。
     * 入参说明：无
     * 返回值说明：无
     */
    createCategory() {
        if (!State.categoryManage.canManage || State.categoryManage.loading || State.categoryManage.busy) return;
        const input = UIController.elements.categoryNameInput;
        const name = input ? input.value.trim() : '';
        if (!name) {
            Toast.show(I18nManager.t('album.category_name_required'));
            return;
        }
        if (name.length > 30) {
            Toast.show(I18nManager.t('album.category_name_too_long'));
            return;
        }
        UIController.setCategoryBusy(true);
        API.createUserCategory(name, () => {
            if (input) input.value = '';
            UIController.setCategoryBusy(false);
            Toast.show(I18nManager.t('album.category_create_success', { name: name }));
            this.loadCategories();
        }, (msg) => {
            UIController.setCategoryBusy(false);
            Toast.show(msg || I18nManager.t('album.category_create_failed'));
        });
    },

    /**
     * 用途说明：弹窗输入新名称并重命名分类，名称未变化时直接忽略。
     * 入参说明：category (Object) - 分类项 {id, name, photo_count}。
     * 返回值说明：无
     */
    renameCategory(category) {
        if (!State.categoryManage.canManage || State.categoryManage.busy || !category) return;
        UIComponents.showInputModal({
            title: I18nManager.t('album.category_rename_title', { name: category.name }),
            placeholder: I18nManager.t('album.category_name_placeholder'),
            initialValue: category.name,
            onConfirm: (value) => {
                const name = (value || '').trim();
                if (!name) {
                    Toast.show(I18nManager.t('album.category_name_required'));
                    return;
                }
                if (name.length > 30) {
                    Toast.show(I18nManager.t('album.category_name_too_long'));
                    return;
                }
                if (name === category.name) return;
                UIController.setCategoryBusy(true);
                API.renameUserCategory(Number(category.id), name, () => {
                    UIController.setCategoryBusy(false);
                    Toast.show(I18nManager.t('album.category_rename_success', { name: name }));
                    this.loadCategories();
                }, (msg) => {
                    UIController.setCategoryBusy(false);
                    Toast.show(msg || I18nManager.t('album.category_rename_failed'));
                });
            }
        });
    },

    /**
     * 用途说明：删除分类前二次确认，明确提示分类下的媒体不会被删除。
     * 入参说明：category (Object) - 分类项 {id, name, photo_count}。
     * 返回值说明：无
     */
    confirmDeleteCategory(category) {
        if (!State.categoryManage.canManage || State.categoryManage.busy || !category) return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('album.category_delete_confirm_title'),
            message: I18nManager.t('album.category_delete_confirm_msg', { name: category.name }),
            confirmText: I18nManager.t('album.category_delete'),
            onConfirm: () => {
                UIController.setCategoryBusy(true);
                API.deleteUserCategory(Number(category.id), () => {
                    UIController.setCategoryBusy(false);
                    Toast.show(I18nManager.t('album.category_delete_success'));
                    this.loadCategories();
                }, (msg) => {
                    UIController.setCategoryBusy(false);
                    Toast.show(msg || I18nManager.t('album.category_delete_failed'));
                });
            }
        });
    },

    /**
     * 用途说明：开始识别前二次确认；暂停恢复不重复弹出确认。
     * 入参说明：无
     * 返回值说明：无
     */
    handleStartFaceRecognition() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        if (State.faceRecognition.paused) {
            this.runStartFaceRecognition();
            return;
        }
        UIComponents.showConfirmModal({
            title: I18nManager.t('album.face_start_confirm_title'),
            message: I18nManager.t('album.face_start_confirm_msg'),
            confirmText: I18nManager.t('album.face_start'),
            onConfirm: () => this.runStartFaceRecognition()
        });
    },

    /**
     * 用途说明：调用后端将当前仓库未识别图片去重入队并启动或恢复识别。
     * 入参说明：无
     * 返回值说明：无
     */
    runStartFaceRecognition() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIController.setFaceBusy(true);
        API.startFaceRecognition((data) => {
            UIController.setFaceBusy(false);
            UIController.renderFaceStatus(data);
            Toast.show(I18nManager.t('album.face_start_success'));
            this.refreshFaceStatus();
        }, (msg) => {
            UIController.setFaceBusy(false);
            Toast.show(msg || I18nManager.t('album.face_start_failed'));
            this.refreshFaceStatus();
        });
    },

    /**
     * 用途说明：请求暂停当前仓库的人脸识别任务。
     * 入参说明：无
     * 返回值说明：无
     */
    handlePauseFaceRecognition() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIController.setFaceBusy(true);
        API.pauseFaceRecognition((data) => {
            UIController.setFaceBusy(false);
            UIController.renderFaceStatus(data);
            Toast.show(I18nManager.t('album.face_pause_success'));
            this.refreshFaceStatus();
        }, (msg) => {
            UIController.setFaceBusy(false);
            Toast.show(msg || I18nManager.t('album.face_pause_failed'));
            this.refreshFaceStatus();
        });
    },

    /**
     * 用途说明：停止识别前二次确认，明确提示会清空整个待识别队列。
     * 入参说明：无
     * 返回值说明：无
     */
    handleStopFaceRecognition() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('album.face_stop_confirm_title'),
            message: I18nManager.t('album.face_stop_confirm_msg'),
            confirmText: I18nManager.t('album.face_stop'),
            onConfirm: () => this.runStopFaceRecognition()
        });
    },

    /**
     * 用途说明：调用后端停止识别并清空当前仓库整个待识别队列。
     * 入参说明：无
     * 返回值说明：无
     */
    runStopFaceRecognition() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIController.setFaceBusy(true);
        API.stopFaceRecognition((data) => {
            UIController.setFaceBusy(false);
            UIController.renderFaceStatus(data);
            Toast.show(I18nManager.t('album.face_stop_success'));
            this.refreshFaceStatus();
        }, (msg) => {
            UIController.setFaceBusy(false);
            Toast.show(msg || I18nManager.t('album.face_stop_failed'));
            this.refreshFaceStatus();
        });
    },

    /**
     * 用途说明：弹出确认框，明确提示清除会先停止识别任务。
     * 入参说明：无
     * 返回值说明：无
     */
    confirmClearFaceData() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIComponents.showConfirmModal({
            title: I18nManager.t('album.face_clear_confirm_title'),
            message: I18nManager.t('album.face_clear_confirm_msg'),
            confirmText: I18nManager.t('album.face_clear'),
            onConfirm: () => this.handleClearFaceData()
        });
    },

    /**
     * 用途说明：调用后端停止识别并清除当前仓库的人脸特征与处理状态。
     * 入参说明：无
     * 返回值说明：无
     */
    handleClearFaceData() {
        if (!State.faceRecognition.canManage || State.faceRecognition.busy) return;
        UIController.setFaceBusy(true);
        API.clearFaceRecognitionData((data) => {
            UIController.setFaceBusy(false);
            UIController.renderFaceStatus(data);
            Toast.show(I18nManager.t('album.face_clear_success'));
            this.refreshFaceStatus();
        }, (msg) => {
            UIController.setFaceBusy(false);
            Toast.show(msg || I18nManager.t('album.face_clear_failed'));
            this.refreshFaceStatus();
        });
    },

    /**
     * 用途说明：获取人脸任务状态并更新界面，任务运行期间自动轮询，结束后提示结果。
     * 入参说明：无
     * 返回值说明：无
     */
    refreshFaceStatus() {
        if (State.faceRecognition.timer) {
            clearTimeout(State.faceRecognition.timer);
            State.faceRecognition.timer = null;
        }
        if (!State.faceRecognition.canManage) return;

        const previousStatus = State.faceRecognition.status;
        API.getFaceStatus((data) => {
            UIController.renderFaceStatus(data);
            if (data.running) {
                State.faceRecognition.timer = setTimeout(() => this.refreshFaceStatus(), 1000);
            } else if (previousStatus === ProgressStatus.PROCESSING) {
                if (data.status === ProgressStatus.COMPLETED || data.status === ProgressStatus.STOPPED) {
                    Toast.show(data.message || I18nManager.t('common.success'));
                } else if (data.status === ProgressStatus.ERROR) {
                    Toast.show(I18nManager.t('common.error') + ': ' + (data.message || ''));
                }
            }
        }, (msg) => {
            console.error(I18nManager.t('album.face_status_load_failed'), msg);
        });
    },

    /**
     * 用途说明：异步获取缩略图同步进度，并根据状态更新 ProgressButtonWidget 的 UI 表现，支持自动轮询。
     * 入参说明：无
     * 返回值说明：无
     */
    syncThumbnailProgress() {
        if (State.thumbnailSync.timer) {
            clearTimeout(State.thumbnailSync.timer);
            State.thumbnailSync.timer = null;
        }

        API.getThumbnailSyncProgress(
            (data) => {
                const { status, progress } = data;
                const widget = State.thumbnailSync.widget;
                if (!widget) return;

                if (status === ProgressStatus.PROCESSING) {
                    State.thumbnailSync.status = ProgressStatus.PROCESSING;
                    widget.setState('processing');
                    const percent = progress.total > 0 ? Math.round((progress.current / progress.total) * 100) : 0;
                    // 设置进度时同时设置文案，格式为：正在处理：当前/总数
                    widget.setProgress(percent, `${I18nManager.t('common.loading')}：${progress.current}/${progress.total}`);

                    // 继续轮询
                    State.thumbnailSync.timer = setTimeout(() => this.syncThumbnailProgress(), 1000);
                } else {
                    // 仅当之前的任务状态不是 idle 时（即刚从 processing 切换过来），才执行状态重置并弹出结果提示
                    if (State.thumbnailSync.status !== ProgressStatus.IDLE) {
                        if (status === ProgressStatus.COMPLETED) {
                            Toast.show(progress.message || I18nManager.t('common.success'));
                        } else if (status === ProgressStatus.ERROR) {
                            Toast.show(I18nManager.t('common.error') + ': ' + progress.message);
                        }
                        State.thumbnailSync.status = ProgressStatus.IDLE;
                        this.loadThumbnailUsage();
                    }
                    widget.setState('idle');
                }
            },
            (msg) => {
                console.error('获取进度失败:', msg);
                if (State.thumbnailSync.widget) {
                    State.thumbnailSync.widget.setState('idle');
                }
                State.thumbnailSync.status = ProgressStatus.IDLE;
            }
        );
    }
};

document.addEventListener('DOMContentLoaded', () => App.init());