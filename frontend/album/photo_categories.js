/**
 * 用途说明：照片分类页面逻辑，负责分类目录与人物目录切换、猫与未检出目录跳转、人物游标分页、头像展示、人物重命名与人物相册跳转。
 * 模块划分：State（状态）、API（接口封装）、UIController（DOM 与渲染）、App（入口与事件绑定）。
 */

// --- 状态管理 ---
const State = {
    view: 'categories', // categories 分类目录 / people 人物目录
    people: [],
    total: 0,
    afterId: 0,
    hasMore: true,
    loading: false,
    loadFailed: false,
    retryReset: true,
    requestToken: 0,
    repoPermission: '',
    categoryCounts: null
};

// --- API 封装 ---
const API = {
    /**
     * 用途说明：获取当前用户在当前仓库中的权限。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCurrentUser(onSuccess, onError) {
        PhotoCategoriesRequest.getCurrentUser(onSuccess, onError);
    },

    /**
     * 用途说明：获取照片分类页面三个入口的有效照片数量。
     * 入参说明：onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCategoryCounts(onSuccess, onError) {
        PhotoCategoriesRequest.getCategoryCounts(onSuccess, onError);
    },

    /**
     * 用途说明：按人物 ID 游标加载一批人物。
     * 入参说明：afterId (number) - 起始人物 ID；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    listPeople(afterId, onSuccess, onError) {
        PhotoCategoriesRequest.listPeople(afterId, 100, onSuccess, onError);
    },

    /**
     * 用途说明：保存人物名称，名称去除首尾空格后须为 1～50 个字符。
     * 入参说明：personId (number) - 人物 ID；name (string) - 新名称；onSuccess (Function) - 成功回调；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    renamePerson(personId, name, onSuccess, onError) {
        PhotoCategoriesRequest.renamePerson(personId, name, onSuccess, onError);
    }
};

// --- UI 控制模块 ---
const UIController = {
    elements: {},

    /**
     * 用途说明：初始化多语言、顶部工具栏、DOM 缓存与页面事件。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        I18nManager.init();
        I18nManager.render();

        this.elements = {
            directorySection: document.getElementById('photo-category-directory'),
            peopleSection: document.getElementById('photo-people-directory'),
            categoryTitle: document.getElementById('photo-category-title'),
            peopleCard: document.getElementById('photo-category-people'),
            catCard: document.getElementById('photo-category-cat'),
            undetectedCard: document.getElementById('photo-category-undetected'),
            peopleCount: document.getElementById('photo-category-people-count'),
            catCount: document.getElementById('photo-category-cat-count'),
            undetectedCount: document.getElementById('photo-category-undetected-count'),
            peopleBack: document.getElementById('photo-people-back'),
            peopleTotal: document.getElementById('photo-people-total'),
            peopleGrid: document.getElementById('photo-people-grid'),
            peopleLoading: document.getElementById('photo-people-loading'),
            peopleEmpty: document.getElementById('photo-people-empty'),
            peopleError: document.getElementById('photo-people-error'),
            peopleErrorText: document.getElementById('photo-people-error-text'),
            peopleRetry: document.getElementById('photo-people-retry'),
            loadMore: document.getElementById('photo-people-load-more'),
            loadMoreBtn: document.getElementById('photo-people-load-more-btn')
        };

        this.updateView();
        this.bindEvents();
        document.addEventListener('appearance:languagechange', () => {
            this.updateHeaderTitle();
            this.renderCategoryCounts();
            this.renderPeople();
        });
    },

    /**
     * 用途说明：绑定分类入口、返回、重试与加载更多事件。
     * 入参说明：无
     * 返回值说明：无
     */
    bindEvents() {
        if (this.elements.peopleCard) {
            this.elements.peopleCard.onclick = () => App.showPeople();
        }
        if (this.elements.catCard) {
            this.elements.catCard.onclick = () => {
                window.location.href = 'album_browse.html?category=cat';
            };
        }
        if (this.elements.undetectedCard) {
            this.elements.undetectedCard.onclick = () => {
                window.location.href = 'album_browse.html?category=undetected';
            };
        }
        if (this.elements.peopleBack) {
            this.elements.peopleBack.onclick = () => App.showCategories();
        }
        if (this.elements.peopleRetry) {
            this.elements.peopleRetry.onclick = () => App.loadPeople(State.retryReset);
        }
        if (this.elements.loadMoreBtn) {
            this.elements.loadMoreBtn.onclick = () => App.loadPeople(false);
        }
        window.addEventListener('popstate', () => {
            State.view = new URLSearchParams(window.location.search).get('view') === 'people' ? 'people' : 'categories';
            this.updateView();
            if (State.view === 'people' && State.people.length === 0) App.loadPeople(true);
        });
    },

    /**
     * 用途说明：更新顶部工具栏标题，人物目录返回分类目录，分类目录直接返回首页。
     * 入参说明：无
     * 返回值说明：无
     */
    updateHeaderTitle() {
        HeaderToolbar.init({
            title: I18nManager.t(State.view === 'people' ? 'album.people_directory' : 'album.photo_categories_title'),
            backCallback: () => {
                if (State.view === 'people') App.showCategories();
                else window.location.href = '../home/home.html';
            }
        });
        document.title = I18nManager.t('album.photo_categories_title');
    },

    /**
     * 用途说明：切换分类目录与人物目录的显示状态。
     * 入参说明：无
     * 返回值说明：无
     */
    updateView() {
        const isPeople = State.view === 'people';
        if (this.elements.directorySection) this.elements.directorySection.classList.toggle('hidden', isPeople);
        if (this.elements.peopleSection) this.elements.peopleSection.classList.toggle('hidden', !isPeople);
        if (this.elements.categoryTitle) {
            this.elements.categoryTitle.textContent = I18nManager.t(isPeople ? 'album.people_directory' : 'album.photo_categories_title');
        }
        this.updateHeaderTitle();
        if (isPeople) this.updateStatus();
    },

    /**
     * 用途说明：渲染人物、猫和未检出入口的照片数量，加载失败时显示占位符。
     * 入参说明：无
     * 返回值说明：无
     */
    renderCategoryCounts() {
        /** @type {Object|null} */
        const counts = State.categoryCounts;
        const entries = [
            [this.elements.peopleCount, counts ? counts.person_photo_count : null],
            [this.elements.catCount, counts ? counts.cat_photo_count : null],
            [this.elements.undetectedCount, counts ? counts.undetected_photo_count : null]
        ];
        entries.forEach(([element, count]) => {
            if (!element) return;
            const value = Number(count);
            element.textContent = Number.isFinite(value) && count !== null
                ? I18nManager.t('album.category_photo_count', { count: value })
                : '—';
        });
    },

    /**
     * 用途说明：更新人物总数、加载状态、空状态、错误状态与加载更多按钮。
     * 入参说明：无
     * 返回值说明：无
     */
    updateStatus() {
        const isEmpty = State.people.length === 0;
        if (this.elements.peopleTotal) {
            this.elements.peopleTotal.textContent = I18nManager.t('album.people_total', { count: State.total });
        }
        if (this.elements.peopleLoading) this.elements.peopleLoading.classList.toggle('hidden', !State.loading);
        if (this.elements.peopleEmpty) this.elements.peopleEmpty.classList.toggle('hidden', State.loading || !isEmpty || State.loadFailed || State.hasMore);
        if (this.elements.peopleError) this.elements.peopleError.classList.toggle('hidden', !State.loadFailed);
        if (this.elements.loadMore) this.elements.loadMore.classList.toggle('hidden', State.loading || !State.hasMore || State.loadFailed);
        if (this.elements.loadMoreBtn) this.elements.loadMoreBtn.disabled = State.loading;
    },

    /**
     * 用途说明：渲染人物卡片，头像加载失败时显示默认人物图标。
     * 入参说明：person (Object) - 人物记录，包含 id、name、display_name、photo_count、face_count、avatar_face_id。
     * 返回值说明：HTMLElement - 人物卡片元素。
     */
    createPersonCard(person) {
        const card = document.createElement('article');
        card.className = 'photo-person-card';
        card.setAttribute('data-person-id', String(person.id));
        card.setAttribute('role', 'link');
        card.setAttribute('tabindex', '0');
        card.setAttribute('aria-label', this.getPersonName(person));
        card.onclick = () => App.openPerson(person);
        card.onkeydown = (event) => {
            if (event.target !== card) return;
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                App.openPerson(person);
            }
        };

        const avatarWrap = document.createElement('div');
        avatarWrap.className = 'photo-person-avatar-wrap';
        const fallback = document.createElement('span');
        fallback.className = 'photo-person-avatar-fallback theme-icon icon-image';
        fallback.setAttribute('aria-hidden', 'true');
        avatarWrap.appendChild(fallback);
        if (person.avatar_face_id) {
            const avatar = document.createElement('img');
            avatar.className = 'photo-person-avatar hidden';
            avatar.alt = this.getPersonName(person);
            avatar.src = PhotoCategoriesRequest.buildAvatarUrl(person.avatar_face_id);
            avatar.onload = () => {
                avatar.classList.remove('hidden');
                fallback.classList.add('hidden');
            };
            avatar.onerror = () => avatar.classList.add('hidden');
            avatarWrap.appendChild(avatar);
        }
        card.appendChild(avatarWrap);

        const info = document.createElement('div');
        info.className = 'photo-person-info';
        const nameRow = document.createElement('div');
        nameRow.className = 'photo-person-name-row';
        const name = document.createElement(State.repoPermission === 'admin' ? 'button' : 'span');
        if (State.repoPermission === 'admin') name.type = 'button';
        name.className = 'photo-person-name';
        name.textContent = this.getPersonName(person);
        if (State.repoPermission === 'admin') {
            name.title = I18nManager.t('album.people_rename');
            name.onclick = (event) => {
                event.stopPropagation();
                App.renamePerson(person);
            };
        }
        nameRow.appendChild(name);
        if (State.repoPermission === 'admin') {
            const renameIcon = document.createElement('span');
            renameIcon.className = 'photo-person-rename-icon theme-icon icon-tools';
            renameIcon.setAttribute('aria-hidden', 'true');
            nameRow.appendChild(renameIcon);
        }
        info.appendChild(nameRow);

        if (!person.is_confirmed) {
            const pending = document.createElement('span');
            pending.className = 'photo-person-pending';
            pending.textContent = I18nManager.t('album.people_pending');
            info.appendChild(pending);
        }

        const stats = document.createElement('span');
        stats.className = 'photo-person-stats';
        stats.textContent = I18nManager.t('album.people_stats', {
            photos: person.photo_count || 0,
            faces: person.face_count || 0
        });
        info.appendChild(stats);
        card.appendChild(info);
        return card;
    },

    /**
     * 用途说明：获取人物显示名称，未命名时使用本地化的“人物 + ID”，不采用后端存储的旧语言默认文案。
     * 入参说明：person (Object) - 人物记录。
     * 返回值说明：string - 人物显示名称。
     */
    getPersonName(person) {
        return person.name || I18nManager.t('album.person_default_name', { id: person.id });
    },

    /**
     * 用途说明：按当前已加载顺序重建人物卡片列表。
     * 入参说明：无
     * 返回值说明：无
     */
    renderPeople() {
        if (!this.elements.peopleGrid) return;
        const fragment = document.createDocumentFragment();
        State.people.forEach(person => fragment.appendChild(this.createPersonCard(person)));
        this.elements.peopleGrid.replaceChildren(fragment);
        this.updateStatus();
    },

    /**
     * 用途说明：单个人物重命名成功后仅更新对应卡片，避免整页刷新。
     * 入参说明：person (Object) - 已更新的人物记录。
     * 返回值说明：无
     */
    updatePersonCard(person) {
        const card = this.elements.peopleGrid ? this.elements.peopleGrid.querySelector(`[data-person-id="${person.id}"]`) : null;
        if (!card) return;
        const newCard = this.createPersonCard(person);
        card.replaceWith(newCard);
    }
};

// --- 应用逻辑主入口 ---
const App = {
    /**
     * 用途说明：初始化页面、读取权限并加载当前视图所需数据。
     * 入参说明：无
     * 返回值说明：无
     */
    init() {
        State.view = new URLSearchParams(window.location.search).get('view') === 'people' ? 'people' : 'categories';
        UIController.init();
        UIController.renderCategoryCounts();
        this.loadCategoryCounts();
        API.getCurrentUser(
            (data) => {
                State.repoPermission = data.repo_permission || '';
                UIController.renderPeople();
                if (State.view === 'people') this.loadPeople(true);
            },
            () => {
                State.repoPermission = '';
                UIController.renderPeople();
                if (State.view === 'people') this.loadPeople(true);
            }
        );
    },

    /**
     * 用途说明：加载三个分类入口的有效照片数量，失败时保留占位符且不影响人物目录。
     * 入参说明：无
     * 返回值说明：无
     */
    loadCategoryCounts() {
        API.getCategoryCounts((data) => {
            State.categoryCounts = {
                person_photo_count: Number(data && data.person_photo_count) || 0,
                cat_photo_count: Number(data && data.cat_photo_count) || 0,
                undetected_photo_count: Number(data && data.undetected_photo_count) || 0
            };
            UIController.renderCategoryCounts();
        }, () => UIController.renderCategoryCounts());
    },

    /**
     * 用途说明：进入人物目录并记录浏览器历史，直接打开时也能返回分类目录。
     * 入参说明：无
     * 返回值说明：无
     */
    showPeople() {
        if (State.view === 'people') return;
        State.view = 'people';
        window.history.pushState({ photoCategoriesView: 'people' }, '', 'photo_categories.html?view=people');
        UIController.updateView();
        this.loadPeople(true);
    },

    /**
     * 用途说明：返回照片分类目录。
     * 入参说明：无
     * 返回值说明：无
     */
    showCategories() {
        if (State.view !== 'people') return;
        State.view = 'categories';
        if (window.history.state && window.history.state.photoCategoriesView === 'people') {
            window.history.back();
            return;
        }
        window.history.replaceState({ photoCategoriesView: 'categories' }, '', 'photo_categories.html');
        UIController.updateView();
    },

    /**
     * 用途说明：分批加载人物目录，重置时清空旧数据与游标。
     * 入参说明：reset (boolean) - true 表示从第一批重新加载；false 表示继续加载下一批。
     * 返回值说明：无
     */
    loadPeople(reset) {
        if (State.loading) return;
        if (!reset && !State.hasMore) return;
        const token = ++State.requestToken;
        State.loading = true;
        State.loadFailed = false;
        State.retryReset = reset;
        if (reset) {
            State.people = [];
            State.total = 0;
            State.afterId = 0;
            State.hasMore = true;
            UIController.renderPeople();
        } else {
            UIController.updateStatus();
        }

        API.listPeople(State.afterId, (data) => {
            if (token !== State.requestToken) return;
            const list = (data && data.list) || [];
            State.total = Number(data && data.total) || 0;
            State.people = State.people.concat(list);
            State.afterId = list.length > 0 ? Number(list[list.length - 1].id) : State.afterId;
            // 后端可能仍在补分组旧脸；即使本批没有人物，也保留继续加载入口。
            State.hasMore = Boolean(data && data.cluster_pending) || (list.length > 0 && State.people.length < State.total);
            State.loading = false;
            UIController.renderPeople();
        }, (message) => {
            if (token !== State.requestToken) return;
            State.loading = false;
            State.loadFailed = true;
            if (this.elementsErrorText()) UIController.elements.peopleErrorText.textContent = message;
            UIController.updateStatus();
        });
    },

    /**
     * 用途说明：安全获取错误文案元素，避免 DOM 尚未初始化时访问失败。
     * 入参说明：无
     * 返回值说明：HTMLElement|null - 错误文案元素。
     */
    elementsErrorText() {
        return UIController.elements.peopleErrorText || null;
    },

    /**
     * 用途说明：跳转到复用现有相册浏览页的人物相册。
     * 入参说明：person (Object) - 人物记录。
     * 返回值说明：无
     */
    openPerson(person) {
        const query = new URLSearchParams({
            person_id: String(person.id),
            person_name: UIController.getPersonName(person)
        });
        window.location.href = `album_browse.html?${query.toString()}`;
    },

    /**
     * 用途说明：弹出人物重命名输入框，仅仓库管理员或系统管理员可操作。
     * 入参说明：person (Object) - 待重命名人物。
     * 返回值说明：无
     */
    renamePerson(person) {
        if (State.repoPermission !== 'admin') return;
        UIComponents.showInputModal({
            title: I18nManager.t('album.people_rename_title', { name: UIController.getPersonName(person) }),
            placeholder: I18nManager.t('album.people_rename_placeholder'),
            initialValue: person.name || '',
            isSmall: true,
            onConfirm: (name) => {
                if (name.length < 1 || name.length > 50) {
                    Toast.show(I18nManager.t('album.people_rename_invalid'));
                    return;
                }
                API.renamePerson(person.id, name, (data) => {
                    const updated = data && data.id ? data : { ...person, name };
                    const index = State.people.findIndex(item => item.id === person.id);
                    if (index >= 0) State.people[index] = updated;
                    UIController.updatePersonCard(updated);
                    Toast.show(I18nManager.t('album.people_rename_success'));
                }, (message) => Toast.show(message));
            }
        });
    }
};

document.addEventListener('DOMContentLoaded', () => App.init());
