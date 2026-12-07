/**
 * 用途说明：照片分类页面 API 请求封装，统一处理人物目录分页、人物重命名与人物头像地址构建。
 * 每个业务方法均提供成功回调 (onSuccess) 与错误回调 (onError)。
 */
const PhotoCategoriesRequest = {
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
     * 用途说明：获取人物、猫和未检出分类入口的有效照片数量。
     * 入参说明：onSuccess (Function) - 成功回调，参数为 {person_photo_count, cat_photo_count, undetected_photo_count}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    getCategoryCounts(onSuccess, onError) {
        Request.get('/api/album/category/counts', {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：按人物 ID 游标分批获取人物目录，避免一次加载全部人物。
     * 入参说明：afterId (number) - 上一批最后一个人物 ID，0 表示第一批；limit (number) - 本批数量；
     *           onSuccess (Function) - 成功回调，参数为 {total, list, limit, sort_by, order}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    listPeople(afterId, limit, onSuccess, onError) {
        const query = new URLSearchParams({
            after_id: String(afterId || 0),
            limit: String(limit || 100)
        });
        Request.get(`/api/album/people?${query.toString()}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：重命名人物，名称去除首尾空格后须为 1～50 个字符。
     * 入参说明：personId (number) - 人物 ID；name (string) - 新名称；
     *           onSuccess (Function) - 成功回调，参数为更新后的人物详情；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    renamePerson(personId, name, onSuccess, onError) {
        Request.post('/api/album/people/rename', { person_id: personId, name }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：批量重命名人物分类，名称去除首尾空格后须为 1～50 个字符；同名人物会自动合并。
     * 入参说明：personIds (number[]) - 人物 ID 列表；name (string) - 新名称；
     *           onSuccess (Function) - 成功回调，参数为 {person, merged_ids}；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    batchRenamePeople(personIds, name, onSuccess, onError) {
        Request.post('/api/album/people/batch-rename', { person_ids: personIds, name }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：获取指定照片中已识别出的全部人脸及当前人物归属。
     * 入参说明：filePath (string) - 照片完整路径；onSuccess (Function) - 成功回调，参数为 {file_path, faces}；
     *           onError (Function) - 失败回调，参数为错误信息。
     * 返回值说明：无
     */
    getFileFaces(filePath, onSuccess, onError) {
        const query = new URLSearchParams({ path: filePath });
        Request.get(`/api/album/face/file?${query.toString()}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：将指定人脸归属到另一个人物，不影响同一照片中的其他人脸。
     * 入参说明：faceId (number) - 人脸记录 ID；personId (number) - 目标人物 ID；
     *           onSuccess (Function) - 成功回调，参数为响应对象；onError (Function) - 失败回调。
     * 返回值说明：无
     */
    correctFace(faceId, personId, onSuccess, onError) {
        Request.post('/api/album/face/correct', { face_id: faceId, person_id: personId }, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    },

    /**
     * 用途说明：构建人脸头像访问地址，由后端按数据库记录裁剪，前端不读取任意物理路径。
     * 入参说明：faceId (number) - 人脸记录 ID。
     * 返回值说明：string - 可直接用于 img.src 的地址。
     */
    buildAvatarUrl(faceId) {
        const token = Request.getCookie('token') || '';
        const repoId = typeof RepoContext !== 'undefined' ? RepoContext.get() : 1;
        return `/api/album/face/avatar?face_id=${encodeURIComponent(faceId)}&token=${encodeURIComponent(token)}&repo_id=${encodeURIComponent(repoId)}`;
    }
};
