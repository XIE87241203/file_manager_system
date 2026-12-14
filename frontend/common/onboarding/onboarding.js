/**
 * @description 首页新手引导公共组件。
 * 说明：组件只负责“判断结果 -> 弹窗 -> 跳转”，不包含任何仓库、文件或扫描业务逻辑；
 * 页面侧仅需在权限确定后调用一次 OnboardingGuide.check()。
 */
const OnboardingGuide = {
    NO_PATH: 'no_path',
    NO_INDEX: 'no_index',

    // 每个阶段弹窗的文案 key 与跳转目标，新增引导阶段只需在这里追加一项
    CONFIG: {
        no_path: {
            icon: 'folder-open',
            titleKey: 'onboarding.no_path_title',
            introKey: 'onboarding.no_path_intro',
            stepKeys: [
                'onboarding.no_path_step_1',
                'onboarding.no_path_step_2',
                'onboarding.no_path_step_3',
                'onboarding.no_path_step_4'
            ],
            tipKey: 'onboarding.no_path_tip',
            primaryKey: 'onboarding.no_path_primary',
            target: '../setting/setting.html'
        },
        no_index: {
            icon: 'refresh',
            titleKey: 'onboarding.no_index_title',
            introKey: 'onboarding.no_index_intro',
            stepKeys: [
                'onboarding.no_index_step_1',
                'onboarding.no_index_step_2',
                'onboarding.no_index_step_3',
                'onboarding.no_index_step_4'
            ],
            tipKey: 'onboarding.no_index_tip',
            primaryKey: 'onboarding.no_index_primary',
            target: '../file_repository/file_repository.html'
        }
    },

    modal: null,
    stage: '',
    previousFocus: null,
    initialized: false,

    /**
     * @description 用途说明：初始化全局监听，仅执行一次。
     * @returns {void} - 返回值说明：无
     */
    init() {
        if (this.initialized) return;
        this.initialized = true;
        document.addEventListener('keydown', (event) => this.handleKeydown(event));
        // 弹窗打开时切换语言，直接按新语言重绘，避免出现中英混排
        document.addEventListener('appearance:languagechange', () => {
            if (this.isOpen()) this.render();
        });
    },

    /**
     * @description 用途说明：请求引导状态并在需要时弹出对应引导。
     * @param {number} repoId - 入参说明：当前仓库 ID。
     * @param {string} permission - 入参说明：当前仓库权限 admin/member。
     * @param {boolean} isAdmin - 入参说明：当前用户是否系统管理员。
     * @returns {void} - 返回值说明：无
     */
    check(repoId, permission, isAdmin) {
        this.init();
        const id = Number(repoId);
        if (!Number.isFinite(id) || id <= 0) return;
        // 成员没有配置目录与建立索引的权限，不弹引导
        if (!isAdmin && permission !== 'admin') return;

        OnboardingRequest.getStatus(
            id,
            (data) => this.handleStatus(data),
            // 引导属于辅助提示，接口失败时保持安静，不阻塞首页
            (message) => console.warn('[Onboarding] 获取引导状态失败:', message)
        );
    },

    /**
     * @description 用途说明：按后端返回的阶段决定是否弹窗。
     * @param {Object} data - 入参说明：引导状态数据 {stage, scan_in_progress}。
     * @returns {void} - 返回值说明：无
     */
    handleStatus(data) {
        if (!data || !data.stage) return;
        const stage = data.stage;
        if (stage !== this.NO_PATH && stage !== this.NO_INDEX) return;
        // 正在建立索引时不打断用户，等任务结束后下次打开首页再提示
        if (stage === this.NO_INDEX && data.scan_in_progress) return;
        this.show(stage);
    },

    /**
     * @description 用途说明：判断引导弹窗当前是否打开。
     * @returns {boolean} - 返回值说明：打开返回 true。
     */
    isOpen() {
        return Boolean(this.modal && !this.modal.classList.contains('hidden'));
    },

    /**
     * @description 用途说明：按阶段创建弹窗并展示。
     * @param {string} stage - 入参说明：引导阶段 no_path / no_index。
     * @returns {void} - 返回值说明：无
     */
    show(stage) {
        if (!this.CONFIG[stage]) return;
        this.ensureModal();
        this.stage = stage;
        this.previousFocus = document.activeElement;
        this.render();
        this.modal.classList.remove('hidden');
        this.modal.setAttribute('aria-hidden', 'false');
        document.body.classList.add('onboarding-open');
        const actionBtn = this.modal.querySelector('#onboarding-action-btn');
        if (actionBtn) actionBtn.focus();
    },

    /**
     * @description 用途说明：关闭引导弹窗，不改动任何服务端状态，下次打开首页仍会提示。
     * @returns {void} - 返回值说明：无
     */
    close() {
        if (!this.isOpen()) return;
        this.modal.classList.add('hidden');
        this.modal.setAttribute('aria-hidden', 'true');
        document.body.classList.remove('onboarding-open');
        if (this.previousFocus && typeof this.previousFocus.focus === 'function') {
            this.previousFocus.focus();
        }
    },

    /**
     * @description 用途说明：跳转到当前阶段对应的处理页面。
     * @returns {void} - 返回值说明：无
     */
    goToTarget() {
        const config = this.CONFIG[this.stage];
        if (!config) return;
        const target = new URL(config.target, window.location.href).href;
        this.close();
        window.location.href = target;
    },

    /**
     * @description 用途说明：懒创建弹窗骨架并绑定基础交互。
     * @returns {void} - 返回值说明：无
     */
    ensureModal() {
        if (this.modal) return;
        const modal = document.createElement('div');
        modal.id = 'onboarding-modal';
        modal.className = 'modal-mask onboarding-modal hidden';
        modal.setAttribute('role', 'dialog');
        modal.setAttribute('aria-modal', 'true');
        modal.setAttribute('aria-hidden', 'true');
        modal.innerHTML = `
            <div class="onboarding-dialog">
                <button id="onboarding-close-icon" class="onboarding-icon-close" type="button">
                    <span class="theme-icon icon-close" aria-hidden="true"></span>
                </button>
                <div id="onboarding-body" class="onboarding-body"></div>
                <div class="onboarding-footer">
                    <button id="onboarding-later-btn" class="onboarding-btn onboarding-btn-secondary" type="button"></button>
                    <button id="onboarding-action-btn" class="onboarding-btn onboarding-btn-primary" type="button"></button>
                </div>
            </div>
        `;
        document.body.appendChild(modal);
        modal.addEventListener('click', (event) => {
            if (event.target === modal) this.close();
        });
        modal.querySelector('#onboarding-close-icon').addEventListener('click', () => this.close());
        modal.querySelector('#onboarding-later-btn').addEventListener('click', () => this.close());
        modal.querySelector('#onboarding-action-btn').addEventListener('click', () => this.goToTarget());
        this.modal = modal;
    },

    /**
     * @description 用途说明：纯文本渲染当前阶段的引导内容，不插入任何 HTML 片段。
     * @returns {void} - 返回值说明：无
     */
    render() {
        const config = this.CONFIG[this.stage];
        if (!this.modal || !config) return;
        const t = (key) => I18nManager.t(key);
        const body = this.modal.querySelector('#onboarding-body');
        body.replaceChildren();

        const iconWrap = document.createElement('div');
        iconWrap.className = 'onboarding-icon';
        const icon = document.createElement('span');
        icon.className = `theme-icon icon-${config.icon}`;
        icon.setAttribute('aria-hidden', 'true');
        iconWrap.appendChild(icon);
        body.appendChild(iconWrap);

        const title = document.createElement('h2');
        title.id = 'onboarding-title';
        title.className = 'onboarding-title';
        title.textContent = t(config.titleKey);
        body.appendChild(title);

        const intro = document.createElement('p');
        intro.className = 'onboarding-intro';
        intro.textContent = t(config.introKey);
        body.appendChild(intro);

        const list = document.createElement('ol');
        list.className = 'onboarding-steps';
        config.stepKeys.forEach((key) => {
            const item = document.createElement('li');
            item.className = 'onboarding-step';
            item.textContent = t(key);
            list.appendChild(item);
        });
        body.appendChild(list);

        if (config.tipKey) {
            const tip = document.createElement('p');
            tip.className = 'onboarding-tip';
            tip.textContent = t(config.tipKey);
            body.appendChild(tip);
        }

        this.modal.setAttribute('aria-labelledby', 'onboarding-title');
        const actionBtn = this.modal.querySelector('#onboarding-action-btn');
        const laterBtn = this.modal.querySelector('#onboarding-later-btn');
        if (actionBtn) actionBtn.textContent = t(config.primaryKey);
        if (laterBtn) laterBtn.textContent = t('onboarding.later');
    },

    /**
     * @description 用途说明：处理 Escape 关闭与 Tab 焦点循环，避免键盘焦点跑到弹窗外。
     * @param {KeyboardEvent} event - 入参说明：文档键盘事件。
     * @returns {void} - 返回值说明：无
     */
    handleKeydown(event) {
        if (!this.isOpen()) return;
        if (event.key === 'Escape') {
            event.preventDefault();
            this.close();
            return;
        }
        if (event.key !== 'Tab') return;
        const focusable = Array.from(this.modal.querySelectorAll('button:not([disabled])'));
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    }
};
