/**
 * 用途说明：相册浏览页面 API 请求封装，统一处理列表查询、缩略图生成、删除与媒体地址构建。
 * 每个业务方法均提供成功回调 (onSuccess) 与错误回调 (onError)。
 */
const AlbumBrowseRequest = {
    /**
     * 用途说明：获取当前登录用户在当前仓库中的权限。
     * 入参说明：onSuccess (Function) - 成功回调，参数为 {username, is_admin, repo_permission}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCurrentUser(onSuccess, onError) {
        Request.get('/api/user/me', {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：构建带 Token 与仓库上下文的查询串（用于 img/video/a 标签直接访问）。
     * 入参说明：无
     * 返回值说明：string - 形如 &token=xxx&repo_id=1 的查询片段。
     */
    buildAuthQuery() {
        const token = Request.getCookie('token') || '';
        const repoId = typeof RepoContext !== 'undefined' ? RepoContext.get() : 1;
        return `&token=${encodeURIComponent(token)}&repo_id=${encodeURIComponent(repoId)}`;
    },

    /**
     * 用途说明：构建缩略图访问地址。
     * 入参说明：thumbPath (string) - 缩略图物理路径。
     * 返回值说明：string - 可直接用于 img.src 的地址。
     */
    buildThumbnailUrl(thumbPath) {
        return `/api/file_repository/thumbnail/view?path=${encodeURIComponent(thumbPath)}${this.buildAuthQuery()}&v=2`;
    },

    /**
     * 用途说明：构建原始媒体预览地址。
     * 入参说明：filePath (string) - 媒体文件完整路径。
     * 返回值说明：string - 可直接用于 img/video src 的地址。
     */
    buildMediaUrl(filePath) {
        return `/api/album/media?path=${encodeURIComponent(filePath)}${this.buildAuthQuery()}`;
    },

    /**
     * 用途说明：构建媒体下载地址。
     * 入参说明：filePath (string) - 媒体文件完整路径。
     * 返回值说明：string - 可直接用于 a.href 的下载地址。
     */
    buildDownloadUrl(filePath) {
        return `/api/album/download?path=${encodeURIComponent(filePath)}${this.buildAuthQuery()}`;
    },

    /**
     * 用途说明：按媒体路径游标获取相册列表，支持向下、包含式锚点定位与向上反向取数。
     * 入参说明：
     *   params (Object) - { last_path, anchor_path, before_path, limit, search, file_type, file_types, sort_by, order_asc,
     *                      person_id, category, user_category_id, favorite_only }，不使用页码参数；
     *                      file_types 为媒体类型数组，传入空数组表示不返回任何媒体。
     *   onSuccess (Function) - 成功回调，参数为不包含 page 字段的游标分页结果对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    list(params, onSuccess, onError) {
        const query = new URLSearchParams({
            last_path: params.last_path || '',
            anchor_path: params.anchor_path || '',
            before_path: params.before_path || '',
            limit: String(params.limit || 50),
            search: params.search || '',
            file_type: params.file_type || '',
            sort_by: params.sort_by || 'album_time',
            order_asc: params.order_asc ? 'true' : 'false'
        });
        if (Array.isArray(params.file_types)) query.set('file_types', params.file_types.join(','));
        if (params.person_id) query.set('person_id', String(params.person_id));
        if (params.category) query.set('category', String(params.category));
        if (params.user_category_id) query.set('user_category_id', String(params.user_category_id));
        if (params.favorite_only) query.set('favorite_only', 'true');
        Request.get(`/api/album/list?${query.toString()}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：获取相册年份、月份、日期或首字母轴及每组首条媒体路径。
     * 入参说明：
     *   params (Object) - { level, year, month, search, file_type, file_types, sort_by, order_asc,
     *                      person_id, category, user_category_id, favorite_only }。
     *   onSuccess (Function) - 成功回调，参数为 { level, items } 轴结果对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    axis(params, onSuccess, onError) {
        const query = new URLSearchParams({
            level: params.level || 'year',
            year: params.year || '',
            month: params.month ? String(params.month) : '',
            search: params.search || '',
            file_type: params.file_type || '',
            sort_by: params.sort_by || 'album_time',
            order_asc: params.order_asc ? 'true' : 'false'
        });
        if (Array.isArray(params.file_types)) query.set('file_types', params.file_types.join(','));
        if (params.person_id) query.set('person_id', String(params.person_id));
        if (params.category) query.set('category', String(params.category));
        if (params.user_category_id) query.set('user_category_id', String(params.user_category_id));
        if (params.favorite_only) query.set('favorite_only', 'true');
        Request.get(`/api/album/axis?${query.toString()}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：获取指定照片的分类纠错信息，无脸图片也会返回有效分类结果。
     * 入参说明：filePath (string) - 照片完整路径；onSuccess (Function) - 成功回调，参数为 FaceFileResult；
     *           onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    getPhotoFileFaces(filePath, onSuccess, onError) {
        /** @type {URLSearchParams} */
        const query = new URLSearchParams({ path: filePath });
        Request.get(`/api/album/face/file?${query.toString()}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：提交照片级分类纠错，auto 表示恢复后端自动识别。
     * 入参说明：payload (Object) - {file_path, category, person_id?} 纠错参数；
     *           onSuccess (Function) - 成功回调，参数为 {file_path, category, person_id, display_name}；
     *           onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    correctPhotoCategory(payload, onSuccess, onError) {
        Request.post('/api/album/category/correct', payload, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：批量提交多张照片的分类纠错，auto 表示恢复后端自动识别。
     * 入参说明：payload (Object) - {file_paths, category, person_id?} 批量纠错参数；
     *           onSuccess (Function) - 成功回调，参数为 {updated_count, skipped_count, category, person_id, display_name, updated_paths}；
     *           onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    correctPhotoCategoryBatch(payload, onSuccess, onError) {
        Request.post('/api/album/category/correct-batch', payload, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：将指定文件批量移入回收站（仅标记，不删除物理文件）。
     * 入参说明：
     *   filePaths (Array<string>) - 媒体文件完整路径列表。
     *   onSuccess (Function) - 成功回调，参数为响应对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    moveToRecycleBin(filePaths, onSuccess, onError) {
        Request.post('/api/file_repository/move_to_recycle_bin', { file_paths: filePaths }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：启动文件索引扫描任务（与文件管理页面共用扫描接口）。
     * 入参说明：
     *   fullScan (boolean) - 是否重新扫描全部索引。
     *   onSuccess (Function) - 成功回调，参数为响应对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    startScan(fullScan, onSuccess, onError) {
        Request.post('/api/file_repository/scan', { full_scan: fullScan }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：启动当前索引缺失媒体信息的手动补全任务。
     * 入参说明：
     *   onSuccess (Function) - 成功回调，参数为响应对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    refreshMetadata(onSuccess, onError) {
        Request.post('/api/file_repository/metadata-refresh', {}, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：停止正在进行的索引扫描任务。
     * 入参说明：
     *   onSuccess (Function) - 成功回调，参数为响应对象。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    stopScan(onSuccess, onError) {
        Request.post('/api/file_repository/stop', {}, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：获取当前索引扫描任务的进度与状态。
     * 入参说明：
     *   onSuccess (Function) - 成功回调，参数为进度数据 { status, progress }。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    getProgress(onSuccess, onError) {
        Request.get('/api/file_repository/progress', {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：获取当前仓库的全部相册用户分类及各分类媒体数量。
     * 入参说明：
     *   onSuccess (Function) - 成功回调，参数为 { items: [{id, name, photo_count}] }。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    listUserCategories(onSuccess, onError) {
        Request.get('/api/album/user-categories', {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：新增相册用户分类，仅系统管理员或仓库管理员可调用。
     * 入参说明：
     *   name (string) - 分类名称，去除首尾空白后 1-30 个字符。
     *   onSuccess (Function) - 成功回调，参数为新建分类 {id, name, photo_count}。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    createUserCategory(name, onSuccess, onError) {
        Request.post('/api/album/user-categories', { name: name }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：为选中的媒体批量设置唯一用户分类，categoryId 为 0 表示移出分类。
     * 入参说明：
     *   filePaths (Array<string>) - 媒体完整路径列表。
     *   categoryId (number) - 目标分类主键，0 表示移出分类。
     *   onSuccess (Function) - 成功回调，参数为 { category_id, category_name, updated_count, removed_count, updated_paths }。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    assignUserCategory(filePaths, categoryId, onSuccess, onError) {
        const payload = {
            file_paths: filePaths,
            category_id: categoryId > 0 ? categoryId : null
        };
        Request.post('/api/album/user-category/assign', payload, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：收藏或取消收藏当前用户的一张图片或视频。
     * 入参说明：
     *   filePath (string) - 媒体完整路径。
     *   favorite (boolean) - true 表示收藏，false 表示取消收藏。
     *   onSuccess (Function) - 成功回调，参数为 { file_path, is_favorite }。
     *   onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    toggleFavorite(filePath, favorite, onSuccess, onError) {
        Request.post('/api/album/favorite', { file_path: filePath, favorite: favorite }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    }
};