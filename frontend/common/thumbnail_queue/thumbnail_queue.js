/**
 * 用途说明：全站统一缩略图入队入口，负责请求去重、异步队列轮询与完成回调分发。
 */
const ThumbnailQueue = {
    /** @type {Map<string, Object>} 以“仓库 ID + 文件路径”为键的进行中请求。 */
    entries: new Map(),
    /** @type {number} 等待队列生成时的轮询间隔（毫秒）。 */
    pollInterval: 2000,
    /** @type {number} 单个文件最多轮询次数，避免失败任务长期占用页面资源。 */
    maxPolls: 150,

    /**
     * 用途说明：请求缩略图；不存在时由后端加入统一生成队列。
     * 入参说明：
     *   filePath (string) - 媒体文件完整路径。
     *   onSuccess (Function) - 成功回调，参数为缩略图路径；已入队但尚未完成时传入 null。
     *   onError (Function) - 失败回调，参数为错误文案。
     *   options (Object) - 可选配置；watch 为 true 时持续轮询直到缩略图生成完成。
     * 返回值说明：无。
     */
    enqueue(filePath, onSuccess, onError, options = {}) {
        if (!filePath) return;
        const repoId = typeof RepoContext !== 'undefined' ? RepoContext.get() : 1;
        const key = `${repoId}:${filePath}`;
        const existing = this.entries.get(key);
        if (existing) {
            existing.callbacks.push({ onSuccess, onError });
            if (options.watch) existing.watch = true;
            return;
        }

        const entry = {
            key: key,
            filePath: filePath,
            callbacks: [{ onSuccess, onError }],
            watch: Boolean(options.watch),
            polls: 0,
            requesting: false,
            timer: null
        };
        this.entries.set(key, entry);
        this.request(entry);
    },

    /**
     * 用途说明：向后端查询缩略图或提交统一生成队列，并按 watch 配置决定是否继续轮询。
     * 入参说明：entry (Object) - ThumbnailQueue.entries 中的请求条目。
     * 返回值说明：无。
     */
    request(entry) {
        if (!entry || entry.requesting || this.entries.get(entry.key) !== entry) return;
        entry.requesting = true;
        Request.post('/api/file_repository/thumbnail/ensure', { file_path: entry.filePath }, {}, false)
            .then(res => {
                entry.requesting = false;
                if (this.entries.get(entry.key) !== entry) return;
                if (res.status === 'success') {
                    const thumbnailPath = res.data && res.data.thumbnail_path ? res.data.thumbnail_path : null;
                    if (thumbnailPath || !entry.watch || entry.polls >= this.maxPolls) {
                        this.finish(entry, thumbnailPath, null);
                        return;
                    }
                    entry.polls += 1;
                    entry.timer = window.setTimeout(() => this.request(entry), this.pollInterval);
                    return;
                }
                this.finish(entry, null, res.message || I18nManager.t('common.error'));
            })
            .catch(err => {
                entry.requesting = false;
                if (this.entries.get(entry.key) !== entry) return;
                this.finish(entry, null, err.message || I18nManager.t('common.network_error'));
            });
    },

    /**
     * 用途说明：结束一个缩略图请求并分发回调，确保每个订阅者只收到一次结果。
     * 入参说明：
     *   entry (Object) - 请求条目。
     *   thumbnailPath (string|null) - 缩略图路径；尚未生成完成时为 null。
     *   errorMessage (string|null) - 错误文案；成功时为 null。
     * 返回值说明：无。
     */
    finish(entry, thumbnailPath, errorMessage) {
        if (entry.timer !== null) window.clearTimeout(entry.timer);
        if (this.entries.get(entry.key) === entry) this.entries.delete(entry.key);
        entry.callbacks.forEach(callback => {
            try {
                if (errorMessage) {
                    if (typeof callback.onError === 'function') callback.onError(errorMessage);
                } else if (typeof callback.onSuccess === 'function') {
                    callback.onSuccess(thumbnailPath);
                }
            } catch (error) {
                console.error(error);
            }
        });
    },

    /**
     * 用途说明：取消指定文件的未完成轮询，页面卸载或不再需要结果时使用。
     * 入参说明：filePath (string) - 媒体文件完整路径。
     * 返回值说明：无。
     */
    cancel(filePath) {
        const repoId = typeof RepoContext !== 'undefined' ? RepoContext.get() : 1;
        const key = `${repoId}:${filePath}`;
        const entry = this.entries.get(key);
        if (!entry) return;
        if (entry.timer !== null) window.clearTimeout(entry.timer);
        this.entries.delete(key);
    }
};
