/**
 * 用途说明：通用图片/视频预览弹窗，统一封装媒体展示、导航、选择、下载、删除、纠错与详情侧边栏。
 */
const MediaPreview = {
    /** @type {HTMLElement|null} 预览遮罩根节点。 */
    mask: null,
    /** @type {HTMLElement|null} 预览媒体容器。 */
    body: null,
    /** @type {HTMLElement|null} 顶部文件名节点。 */
    name: null,
    /** @type {HTMLElement|null} 详情侧边栏节点。 */
    detailPanel: null,
    /** @type {Object|null} 当前预览配置。 */
    options: null,
    /** @type {Array<Object>} 当前预览媒体列表。 */
    items: [],
    /** @type {number} 当前预览索引，-1 表示未打开。 */
    index: -1,
    /** @type {Object} 预览按钮与详情节点缓存。 */
    elements: {},
    /** @type {Object} 详情字段节点缓存。 */
    detailFields: {},
    /** @type {number} 详情侧边栏宽度（像素），0 表示使用 CSS 默认宽度。 */
    detailWidth: 0,
    /** @type {boolean} 是否正在拖动详情侧边栏。 */
    detailResizing: false,
    /** @type {number} 拖动开始时的鼠标横坐标。 */
    detailDragStartX: 0,
    /** @type {number} 拖动开始时的侧边栏宽度。 */
    detailDragStartWidth: 0,

    /**
     * 用途说明：打开媒体预览。
     * 入参说明：
     *   items (Array<Object>) - 媒体列表，元素需包含 file_path、file_name、file_type 等字段。
     *   index (number) - 初始媒体索引。
     *   options (Object) - 显示开关与业务回调，详见 open 方法内默认配置。
     * 返回值说明：无。
     */
    open(items, index, options = {}) {
        this.init();
        this.options = Object.assign({
            showNavigation: true,
            showSelect: true,
            showDownload: true,
            showDelete: false,
            showCorrect: false,
            canShowCorrect: () => true,
            showDetail: true,
            showFavorite: false,
            isFavorite: () => false,
            onFavorite: null,
            closeOnImageClick: true,
            buildMediaUrl: filePath => `/api/album/media?path=${encodeURIComponent(filePath)}&token=${encodeURIComponent(Request.getCookie('token') || '')}&repo_id=${encodeURIComponent(typeof RepoContext !== 'undefined' ? RepoContext.get() : 1)}`,
            isSelected: () => false,
            getSelectedCount: () => 0,
            onSelect: null,
            onDownload: null,
            onDelete: null,
            onCorrect: null,
            onClose: null
        }, options || {});
        this.items = Array.isArray(items) ? items : [];
        this.configureVisibility();
        this.show(index);
    },

    /**
     * 用途说明：初始化组件 DOM、事件与多语言文本，整个页面只创建一次。
     * 入参说明：无。
     * 返回值说明：无。
     */
    init() {
        if (this.mask) return;
        this.buildElements();
        this.bindEvents();
        this.refreshLanguage();
        document.addEventListener('appearance:languagechange', () => this.refreshLanguage());
    },

    /**
     * 用途说明：创建预览遮罩、工具栏、导航按钮和详情侧边栏。
     * 入参说明：无。
     * 返回值说明：无。
     */
    buildElements() {
        this.mask = document.createElement('div');
        this.mask.className = 'media-preview-mask hidden';
        this.mask.setAttribute('role', 'dialog');
        this.mask.setAttribute('aria-modal', 'true');
        this.mask.setAttribute('aria-hidden', 'true');

        const top = document.createElement('div');
        top.className = 'media-preview-top';
        this.name = document.createElement('div');
        this.name.className = 'media-preview-name';
        const actions = document.createElement('div');
        actions.className = 'media-preview-actions';

        const selectBtn = this.createIconButton('media-preview-btn media-preview-btn-select', 'icon-check', 'album.select_item');
        const selectedCount = document.createElement('span');
        selectedCount.className = 'media-preview-selected-count hidden';
        const favoriteBtn = document.createElement('button');
        favoriteBtn.type = 'button';
        favoriteBtn.className = 'media-preview-favorite hidden';
        favoriteBtn.dataset.titleKey = 'album.favorite';
        favoriteBtn.title = I18nManager.t('album.favorite');
        favoriteBtn.setAttribute('aria-label', favoriteBtn.title);
        const favoriteIcon = document.createElement('span');
        favoriteIcon.className = 'theme-icon icon-heart';
        favoriteIcon.setAttribute('aria-hidden', 'true');
        const favoriteLabel = document.createElement('span');
        favoriteLabel.className = 'media-preview-favorite-label';
        favoriteLabel.textContent = I18nManager.t('album.favorite');
        favoriteBtn.append(favoriteIcon, favoriteLabel);
        const downloadBtn = this.createIconButton('media-preview-btn', 'icon-download', 'album.download');
        const correctBtn = this.createIconButton('media-preview-btn hidden', 'icon-tools', 'album.correct_open');
        const deleteBtn = this.createIconButton('media-preview-btn media-preview-btn-danger hidden', 'icon-trash', 'album.delete');
        const detailBtn = this.createIconButton('media-preview-btn', 'icon-info', 'album.detail_open');
        const closeBtn = this.createIconButton('media-preview-btn', 'icon-close', 'album.preview_close');
        actions.append(selectBtn, selectedCount, favoriteBtn, downloadBtn, correctBtn, deleteBtn, detailBtn, closeBtn);
        top.append(this.name, actions);

        const prevBtn = this.createIconButton('media-preview-nav media-preview-prev', 'icon-chevron-left', 'album.preview_prev');
        this.body = document.createElement('div');
        this.body.className = 'media-preview-body';
        const nextBtn = this.createIconButton('media-preview-nav media-preview-next', 'icon-chevron-right', 'album.preview_next');
        this.mask.append(top, prevBtn, this.body, nextBtn);

        this.detailPanel = document.createElement('aside');
        this.detailPanel.className = 'media-detail-panel hidden';
        this.detailPanel.setAttribute('aria-hidden', 'true');
        const resize = document.createElement('div');
        resize.className = 'media-detail-resize';
        resize.title = I18nManager.t('album.detail_resize');
        const header = document.createElement('div');
        header.className = 'media-detail-header';
        const title = document.createElement('h3');
        title.className = 'media-detail-title';
        title.textContent = I18nManager.t('album.detail_title');
        const detailClose = this.createIconButton('media-detail-close', 'icon-close', 'album.detail_close');
        header.append(title, detailClose);
        const list = document.createElement('dl');
        list.className = 'media-detail-list';
        const nameRow = this.createDetailRow('album.detail_name');
        const pathRow = this.createDetailRow('album.detail_path');
        const captureRow = this.createDetailRow('album.detail_capture_time');
        const mtimeRow = this.createDetailRow('album.detail_mtime');
        const sizeRow = this.createDetailRow('album.detail_size');
        const locationRow = this.createDetailRow('album.detail_location');
        list.append(nameRow.row, pathRow.row, captureRow.row, mtimeRow.row, sizeRow.row, locationRow.row);
        this.detailPanel.append(resize, header, list);
        document.body.append(this.mask, this.detailPanel);

        this.elements = {
            selectBtn: selectBtn,
            selectedCount: selectedCount,
            favoriteBtn: favoriteBtn,
            favoriteIcon: favoriteIcon,
            favoriteLabel: favoriteLabel,
            downloadBtn: downloadBtn,
            correctBtn: correctBtn,
            deleteBtn: deleteBtn,
            detailBtn: detailBtn,
            closeBtn: closeBtn,
            prevBtn: prevBtn,
            nextBtn: nextBtn,
            detailClose: detailClose,
            resize: resize
        };
        this.detailFields = {
            name: nameRow.value,
            path: pathRow.value,
            captureTime: captureRow.value,
            mtime: mtimeRow.value,
            size: sizeRow.value,
            location: locationRow.value
        };
    },

    /**
     * 用途说明：创建带主题图标的预览按钮。
     * 入参说明：
     *   className (string) - 按钮 CSS 类名。
     *   iconClass (string) - 主题图标 CSS 类名。
     *   titleKey (string) - 按钮提示文案的多语言 Key。
     * 返回值说明：HTMLButtonElement - 创建好的按钮。
     */
    createIconButton(className, iconClass, titleKey) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = className;
        button.dataset.titleKey = titleKey;
        button.title = I18nManager.t(titleKey);
        button.setAttribute('aria-label', button.title);
        const icon = document.createElement('span');
        icon.className = `theme-icon ${iconClass}`;
        icon.setAttribute('aria-hidden', 'true');
        button.appendChild(icon);
        return button;
    },

    /**
     * 用途说明：创建详情侧边栏中的一行字段。
     * 入参说明：labelKey (string) - 字段标题的多语言 Key。
     * 返回值说明：Object - {row, value}，row 为整行节点，value 为字段值节点。
     */
    createDetailRow(labelKey) {
        const row = document.createElement('div');
        row.className = 'media-detail-row';
        const label = document.createElement('dt');
        label.dataset.i18n = labelKey;
        label.textContent = I18nManager.t(labelKey);
        const value = document.createElement('dd');
        row.append(label, value);
        return { row: row, value: value };
    },

    /**
     * 用途说明：绑定预览按钮、遮罩、键盘与详情侧边栏拖动事件。
     * 入参说明：无。
     * 返回值说明：无。
     */
    bindEvents() {
        this.elements.closeBtn.onclick = () => this.close();
        this.elements.prevBtn.onclick = () => this.step(-1);
        this.elements.nextBtn.onclick = () => this.step(1);
        this.elements.downloadBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (item && this.options && typeof this.options.onDownload === 'function') this.options.onDownload(item);
        };
        this.elements.selectBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (!item || !this.options || typeof this.options.onSelect !== 'function') return;
            const selected = !this.options.isSelected(item.file_path);
            this.options.onSelect(item, selected);
            this.syncSelection();
        };
        this.elements.deleteBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (item && this.options && typeof this.options.onDelete === 'function') this.options.onDelete(item);
        };
        this.elements.favoriteBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (!item || !this.options || typeof this.options.onFavorite !== 'function') return;
            // 只把目标状态交给页面逻辑处理，等接口成功后再由页面更新数据并调用 syncFavorite，
            // 避免接口失败时预览按钮出现与实际收藏状态不一致的乐观更新。
            const nextFavorite = !this.options.isFavorite(item.file_path);
            this.options.onFavorite(item, nextFavorite);
        };
        this.elements.correctBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (item && this.options && typeof this.options.onCorrect === 'function') this.options.onCorrect(item);
        };
        this.elements.detailBtn.onclick = () => {
            const item = this.getCurrentItem();
            if (item) this.showDetail(item);
        };
        this.elements.detailClose.onclick = () => this.closeDetail();
        this.mask.addEventListener('click', event => {
            if (event.target === this.mask) this.close();
        });
        document.addEventListener('keydown', event => this.handleKeydown(event));

        const applyWidth = width => {
            const viewportWidth = window.innerWidth || document.documentElement.clientWidth || 0;
            let targetWidth = width;
            if (viewportWidth > 0) {
                targetWidth = Math.min(viewportWidth * 0.8, Math.max(viewportWidth * 0.2, width));
            }
            this.detailWidth = targetWidth;
            this.detailPanel.style.width = `${Math.round(targetWidth)}px`;
        };
        this.elements.resize.addEventListener('pointerdown', event => {
            if (this.detailPanel.classList.contains('hidden')) return;
            this.detailResizing = true;
            this.detailDragStartX = event.clientX;
            this.detailDragStartWidth = this.detailPanel.getBoundingClientRect().width;
            this.elements.resize.setPointerCapture(event.pointerId);
            event.preventDefault();
        });
        this.elements.resize.addEventListener('pointermove', event => {
            if (!this.detailResizing) return;
            applyWidth(this.detailDragStartWidth + (this.detailDragStartX - event.clientX));
        });
        const stopResize = event => {
            if (!this.detailResizing) return;
            this.detailResizing = false;
            if (this.elements.resize.hasPointerCapture(event.pointerId)) {
                this.elements.resize.releasePointerCapture(event.pointerId);
            }
        };
        this.elements.resize.addEventListener('pointerup', stopResize);
        this.elements.resize.addEventListener('pointercancel', stopResize);
        window.addEventListener('resize', () => {
            if (this.detailWidth > 0 && this.detailPanel && !this.detailPanel.classList.contains('hidden')) {
                applyWidth(this.detailWidth);
            }
        });
    },

    /**
     * 用途说明：根据当前配置显示或隐藏导航与操作按钮。
     * 入参说明：无。
     * 返回值说明：无。
     */
    configureVisibility() {
        if (!this.options) return;
        const hasMultiple = this.items.length > 1;
        this.elements.selectBtn.classList.toggle('hidden', !this.options.showSelect);
        this.elements.downloadBtn.classList.toggle('hidden', !this.options.showDownload);
        this.elements.deleteBtn.classList.toggle('hidden', !this.options.showDelete);
        this.elements.correctBtn.classList.toggle('hidden', !this.options.showCorrect);
        this.elements.detailBtn.classList.toggle('hidden', !this.options.showDetail);
        this.elements.favoriteBtn.classList.toggle('hidden', !this.options.showFavorite);
        this.elements.prevBtn.classList.toggle('hidden', !this.options.showNavigation || !hasMultiple);
        this.elements.nextBtn.classList.toggle('hidden', !this.options.showNavigation || !hasMultiple);
    },

    /**
     * 用途说明：按索引展示媒体内容，并同步工具栏状态。
     * 入参说明：index (number) - 媒体索引。
     * 返回值说明：无。
     */
    show(index) {
        if (index < 0 || index >= this.items.length) return;
        this.index = index;
        const item = this.items[index];
        this.mask.classList.remove('hidden');
        this.mask.setAttribute('aria-hidden', 'false');
        document.body.classList.add('media-preview-open');
        this.closeDetail();
        this.name.textContent = item.file_name || '';
        this.elements.correctBtn.classList.toggle('hidden', !this.options.showCorrect || !this.options.canShowCorrect(item));
        this.renderMedia(item);
        this.syncSelection();
        this.syncFavorite();
    },

    /**
     * 用途说明：在预览容器中创建图片或视频节点。
     * 入参说明：item (Object) - 当前媒体数据。
     * 返回值说明：无。
     */
    renderMedia(item) {
        this.body.replaceChildren();
        if (!this.options || typeof this.options.buildMediaUrl !== 'function') return;
        if (item.file_type === 'video') {
            const video = document.createElement('video');
            video.className = 'media-preview-media';
            video.controls = true;
            video.autoplay = false;
            video.preload = 'metadata';
            video.playsInline = true;
            video.src = this.options.buildMediaUrl(item.file_path);
            this.body.appendChild(video);
            return;
        }
        const image = document.createElement('img');
        image.className = 'media-preview-media media-preview-image';
        image.alt = item.file_name || '';
        image.src = this.options.buildMediaUrl(item.file_path);
        if (this.options.closeOnImageClick) image.onclick = () => this.close();
        this.body.appendChild(image);
    },

    /**
     * 用途说明：循环切换上一张或下一张，仅配置启用导航时生效。
     * 入参说明：step (number) - -1 表示上一张，1 表示下一张。
     * 返回值说明：无。
     */
    step(step) {
        if (!this.options || !this.options.showNavigation || this.items.length <= 1 || this.index < 0) return;
        const nextIndex = (this.index + step + this.items.length) % this.items.length;
        this.show(nextIndex);
    },

    /**
     * 用途说明：同步当前媒体选中状态与已选数量。
     * 入参说明：无。
     * 返回值说明：无。
     */
    syncSelection() {
        const item = this.getCurrentItem();
        if (!item || !this.options) return;
        const selected = Boolean(this.options.isSelected && this.options.isSelected(item.file_path));
        this.elements.selectBtn.classList.toggle('is-selected', selected);
        const title = I18nManager.t(selected ? 'album.deselect_item' : 'album.select_item');
        this.elements.selectBtn.title = title;
        this.elements.selectBtn.setAttribute('aria-label', title);
        const count = Number(this.options.getSelectedCount ? this.options.getSelectedCount() : 0);
        this.elements.selectedCount.textContent = I18nManager.t('album.selected_count', { count: count });
        this.elements.selectedCount.classList.toggle('hidden', count === 0 || !this.options.showSelect);
    },

    /**
     * 用途说明：同步预览右上角收藏按钮的选中样式、图标与文案。
     * 入参说明：无。
     * 返回值说明：无。
     */
    syncFavorite() {
        const item = this.getCurrentItem();
        if (!item || !this.options || !this.elements.favoriteBtn) return;
        const favorite = Boolean(this.options.isFavorite ? this.options.isFavorite(item.file_path) : item.is_favorite);
        this.elements.favoriteBtn.classList.toggle('is-favorite', favorite);
        this.elements.favoriteIcon.className = `theme-icon ${favorite ? 'icon-heart-filled' : 'icon-heart'}`;
        this.elements.favoriteLabel.textContent = I18nManager.t(
            favorite ? 'album.favorited' : 'album.favorite'
        );
        const title = I18nManager.t(favorite ? 'album.favorite_remove' : 'album.favorite_add');
        this.elements.favoriteBtn.title = title;
        this.elements.favoriteBtn.setAttribute('aria-label', title);
    },

    /**
     * 用途说明：打开详情侧边栏并填充当前媒体信息。
     * 入参说明：item (Object) - 当前媒体数据。
     * 返回值说明：无。
     */
    showDetail(item) {
        if (!item || !this.detailPanel) return;
        const unknownText = I18nManager.t('album.detail_unknown');
        const noInfoValue = '__NO_INFO__';
        const setText = (element, value) => {
            const displayValue = value === noInfoValue ? '' : value;
            if (element) element.textContent = displayValue || unknownText;
        };
        setText(this.detailFields.name, item.file_name);
        setText(this.detailFields.path, item.file_path);
        setText(this.detailFields.captureTime, item.file_exif_time);
        setText(this.detailFields.mtime, item.file_mtime);
        setText(this.detailFields.size, item.file_size ? this.formatFileSize(item.file_size) : '');
        setText(this.detailFields.location, item.file_location);
        this.detailPanel.classList.remove('hidden');
        this.detailPanel.setAttribute('aria-hidden', 'false');
    },

    /**
     * 用途说明：关闭详情侧边栏。
     * 入参说明：无。
     * 返回值说明：无。
     */
    closeDetail() {
        if (!this.detailPanel) return;
        this.detailPanel.classList.add('hidden');
        this.detailPanel.setAttribute('aria-hidden', 'true');
    },

    /**
     * 用途说明：关闭预览、停止视频播放并清理当前状态。
     * 入参说明：无。
     * 返回值说明：无。
     */
    close() {
        if (!this.mask || this.mask.classList.contains('hidden')) return;
        this.mask.classList.add('hidden');
        this.mask.setAttribute('aria-hidden', 'true');
        this.body.replaceChildren();
        this.closeDetail();
        document.body.classList.remove('media-preview-open');
        this.index = -1;
        if (this.options && typeof this.options.onClose === 'function') this.options.onClose();
    },

    /**
     * 用途说明：处理预览打开时的 Esc 与方向键操作。
     * 入参说明：event (KeyboardEvent) - 键盘事件。
     * 返回值说明：无。
     */
    handleKeydown(event) {
        if (!this.mask || !this.detailPanel) return;
        const previewOpen = !this.mask.classList.contains('hidden');
        const detailOpen = !this.detailPanel.classList.contains('hidden');
        if (!previewOpen && !detailOpen) return;
        if (event.key === 'Escape') {
            if (detailOpen) this.closeDetail();
            else if (previewOpen) this.close();
            return;
        }
        if (!previewOpen) return;
        if (event.key === 'ArrowLeft') this.step(-1);
        else if (event.key === 'ArrowRight') this.step(1);
    },

    /**
     * 用途说明：语言切换后刷新动态按钮与详情字段标题。
     * 入参说明：无。
     * 返回值说明：无。
     */
    refreshLanguage() {
        if (!this.elements.selectBtn) return;
        this.elements.selectBtn.title = I18nManager.t(this.getCurrentItem() && this.options && this.options.isSelected(this.getCurrentItem().file_path) ? 'album.deselect_item' : 'album.select_item');
        this.elements.downloadBtn.title = I18nManager.t('album.download');
        this.elements.correctBtn.title = I18nManager.t('album.correct_open');
        this.elements.deleteBtn.title = I18nManager.t('album.delete');
        this.elements.detailBtn.title = I18nManager.t('album.detail_open');
        this.elements.closeBtn.title = I18nManager.t('album.preview_close');
        this.elements.prevBtn.title = I18nManager.t('album.preview_prev');
        this.elements.nextBtn.title = I18nManager.t('album.preview_next');
        this.elements.detailClose.title = I18nManager.t('album.detail_close');
        this.elements.resize.title = I18nManager.t('album.detail_resize');
        const detailTitle = this.detailPanel.querySelector('.media-detail-title');
        if (detailTitle) detailTitle.textContent = I18nManager.t('album.detail_title');
        Object.values(this.elements).forEach(element => {
            if (element && element.dataset && element.dataset.titleKey) {
                element.setAttribute('aria-label', element.title);
            }
        });
        document.querySelectorAll('.media-detail-row dt[data-i18n]').forEach(label => {
            label.textContent = I18nManager.t(label.dataset.i18n);
        });
        this.syncSelection();
        this.syncFavorite();
    },

    /**
     * 用途说明：获取当前预览媒体对象。
     * 入参说明：无。
     * 返回值说明：Object|null - 当前媒体对象，未打开时返回 null。
     */
    getCurrentItem() {
        return this.index >= 0 && this.index < this.items.length ? this.items[this.index] : null;
    },

    /**
     * 用途说明：将字节数格式化为易读的文件大小文本。
     * 入参说明：bytes (number) - 文件大小（字节）。
     * 返回值说明：string - 形如 '1.25 MB' 的文本。
     */
    formatFileSize(bytes) {
        const size = Number(bytes) || 0;
        if (size <= 0) return '0 B';
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        const index = Math.min(units.length - 1, Math.floor(Math.log(size) / Math.log(1024)));
        const value = size / Math.pow(1024, index);
        return `${index === 0 ? value : value.toFixed(2)} ${units[index]}`;
    }
};
