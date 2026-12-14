/**
 * @description 新手引导相关 API 请求封装
 */
const OnboardingRequest = {
    /**
     * @description 用途说明：获取当前仓库的新手引导阶段
     * @param {number} repoId - 入参说明：当前仓库 ID
     * @param {Function} onSuccess - 入参说明：成功回调，参数为 {repo_id, stage, directory_count, indexed_count, scan_in_progress}
     * @param {Function} onError - 入参说明：失败回调，参数为错误信息
     * @returns {void} - 返回值说明：无
     */
    getStatus(repoId, onSuccess, onError) {
        Request.get(`/api/onboarding/status?repo_id=${encodeURIComponent(repoId)}`, {}, false)
            .then(res => {
                if (res.status === 'success') onSuccess(res.data);
                else onError(res.message);
            })
            .catch(err => onError(err.message || I18nManager.t('common.network_error')));
    }
};
