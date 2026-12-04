/**
 * 用途说明：前端全局异常上报工具，捕获运行时错误和未处理 Promise 拒绝并写入后端日志。
 * 说明：只上报已登录页面，失败时静默丢弃，不显示加载蒙版或 Toast，避免影响正常交互。
 */
const GlobalErrorReporter = {
    State: {
        installed: false,
        reporting: false,
        windowMs: 60000,
        maxReportsPerWindow: 10,
        dedupMs: 60000,
        maxSeenKeys: 80,
        maxMessageLength: 1000,
        maxStackLength: 8000,
        reportTimes: [],
        seen: Object.create(null)
    },

    API: {
        /**
         * 用途说明：读取当前登录 Token。
         * 入参说明：无。
         * 返回值说明：string|null - Cookie 中的 Token，未登录时返回 null。
         */
        getToken: function() {
            try {
                if (typeof Request !== 'undefined') {
                    return Request.getCookie('token');
                }
            } catch (error) {
                return null;
            }
            return null;
        },

        /**
         * 用途说明：获取后端 API 基础地址。
         * 入参说明：无。
         * 返回值说明：string - API 基础地址。
         */
        getBaseUrl: function() {
            try {
                if (typeof Request !== 'undefined' && Request.baseUrl) {
                    return Request.baseUrl;
                }
            } catch (error) {
                return window.location.origin;
            }
            return window.location.origin;
        },

        /**
         * 用途说明：把前端异常发送到后端统一日志接口。
         * 入参说明：payload (Object) - 包含 page、source、message、stack 的上报数据。
         * 返回值说明：无；请求失败时静默忽略。
         */
        report: function(payload) {
            const token = this.getToken();
            if (!token) {
                return;
            }
            const headers = {
                'Content-Type': 'application/json',
                'Authorization': token
            };
            try {
                if (typeof RepoContext !== 'undefined') {
                    headers['X-Repo-Id'] = String(RepoContext.get());
                }
            } catch (error) {
                // 仓库上下文不可用时使用后端默认仓库。
            }
            fetch(this.getBaseUrl() + '/api/system/client-error', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify(payload),
                keepalive: true
            }).catch(function() {
                // 异常上报失败不能再次触发全局捕获，静默忽略。
            });
        }
    },

    App: {
        /**
         * 用途说明：初始化全局异常监听，重复调用不会重复注册。
         * 入参说明：无。
         * 返回值说明：无。
         */
        init: function() {
            if (GlobalErrorReporter.State.installed) {
                return;
            }
            GlobalErrorReporter.State.installed = true;
            window.addEventListener('error', this.handleWindowError.bind(this), true);
            window.addEventListener('unhandledrejection', this.handleUnhandledRejection.bind(this));
        },

        /**
         * 用途说明：处理 window error 事件。
         * 入参说明：event (ErrorEvent) - 浏览器运行时错误事件。
         * 返回值说明：无。
         */
        handleWindowError: function(event) {
            if (!event || !event.message) {
                return;
            }
            if (event.target && event.target !== window) {
                return;
            }
            const source = (event.filename || '') + ':' + (event.lineno || 0) + ':' + (event.colno || 0);
            const stack = event.error && event.error.stack ? event.error.stack : '';
            this.reportError(event.message, source, stack);
        },

        /**
         * 用途说明：处理未处理的 Promise 拒绝。
         * 入参说明：event (PromiseRejectionEvent) - 未处理拒绝事件。
         * 返回值说明：无。
         */
        handleUnhandledRejection: function(event) {
            const reason = event ? event.reason : null;
            if (reason && reason.__skipGlobalReport) {
                return;
            }
            let message = '';
            let stack = '';
            if (reason instanceof Error) {
                message = reason.message || reason.name || '';
                stack = reason.stack || '';
            } else if (typeof reason === 'string') {
                message = reason;
            } else {
                try {
                    message = JSON.stringify(reason);
                } catch (error) {
                    message = String(reason);
                }
            }
            this.reportError(message || String(reason), 'unhandledrejection', stack);
        },

        /**
         * 用途说明：过滤重复和高频异常后提交上报。
         * 入参说明：
         *   message (string) - 异常摘要。
         *   source (string) - 异常来源位置。
         *   stack (string) - 异常堆栈。
         * 返回值说明：无。
         */
        reportError: function(message, source, stack) {
            if (GlobalErrorReporter.State.reporting) {
                return;
            }
            const key = message + '|' + source + '|' + window.location.pathname;
            if (!this.shouldReport(key)) {
                return;
            }
            GlobalErrorReporter.State.reporting = true;
            try {
                GlobalErrorReporter.API.report({
                    page: window.location.pathname,
                    source: this.truncate(source, 500),
                    message: this.truncate(message, GlobalErrorReporter.State.maxMessageLength),
                    stack: this.truncate(stack, GlobalErrorReporter.State.maxStackLength)
                });
            } finally {
                GlobalErrorReporter.State.reporting = false;
            }
        },

        /**
         * 用途说明：执行去重和每分钟上报次数限制。
         * 入参说明：key (string) - 去重键。
         * 返回值说明：boolean - 允许上报返回 true，否则返回 false。
         */
        shouldReport: function(key) {
            const now = Date.now();
            const lastTime = GlobalErrorReporter.State.seen[key];
            if (lastTime && now - lastTime < GlobalErrorReporter.State.dedupMs) {
                return false;
            }
            GlobalErrorReporter.State.seen[key] = now;
            this.cleanSeen(now);
            GlobalErrorReporter.State.reportTimes = GlobalErrorReporter.State.reportTimes.filter(function(item) {
                return now - item < GlobalErrorReporter.State.windowMs;
            }, this);
            if (GlobalErrorReporter.State.reportTimes.length >= GlobalErrorReporter.State.maxReportsPerWindow) {
                return false;
            }
            GlobalErrorReporter.State.reportTimes.push(now);
            return true;
        },

        /**
         * 用途说明：清理过期去重键，避免长时间运行后无限增长。
         * 入参说明：now (number) - 当前时间戳。
         * 返回值说明：无。
         */
        cleanSeen: function(now) {
            const keys = Object.keys(GlobalErrorReporter.State.seen);
            if (keys.length <= GlobalErrorReporter.State.maxSeenKeys) {
                return;
            }
            keys.forEach(function(key) {
                if (now - GlobalErrorReporter.State.seen[key] >= GlobalErrorReporter.State.dedupMs) {
                    delete GlobalErrorReporter.State.seen[key];
                }
            });
        },

        /**
         * 用途说明：截断字段长度，避免请求体超过后端限制。
         * 入参说明：
         *   value (any) - 原始字段值。
         *   maxLength (number) - 最大字符数。
         * 返回值说明：string - 截断后的字符串。
         */
        truncate: function(value, maxLength) {
            const text = value === null || value === undefined ? '' : String(value);
            return text.length > maxLength ? text.slice(0, maxLength) : text;
        }
    }
};

GlobalErrorReporter.App.init();
