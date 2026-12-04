import hashlib
import json
import math
import os
import sys
from dataclasses import asdict, fields
from typing import Dict, Any, Callable, List, Optional

from backend.common.i18n_utils import I18nUtils, t
from backend.common.log_utils import LogUtils
from backend.common.password_utils import ALGORITHM, hash_password, is_hashed
from backend.common.timezone_utils import (
    DEFAULT_TIMEZONE_OFFSET_MINUTES,
    MAX_TIMEZONE_OFFSET_MINUTES,
    MIN_TIMEZONE_OFFSET_MINUTES,
)
from backend.common.utils import Utils
from backend.model.db.user_db_model import UserDBModel
from backend.setting.setting_models import (
    DEFAULT_FACE_SIMILARITY_THRESHOLD,
    MAX_FACE_SIMILARITY_THRESHOLD,
    MIN_FACE_SIMILARITY_THRESHOLD,
    AppConfig,
)


class SettingService:
    """
    用途：配置服务类，负责管理系统配置的加载、保存、更新以及敏感信息的处理。
    """

    # 内部映射：JSON 键名 (大写) -> AppConfig 属性名 (小写)
    _SECTION_MAPPING = {
        "USER_DATA": "user_data",
        "FILE_REPOSITORY": "file_repository",
        "DUPLICATE_CHECK": "duplicate_check",
        "FILE_NAME_ENTRY": "file_name_entry",
        "ALBUM": "album",
        "LOG_MANAGEMENT": "log_management"
    }

    def __init__(self) -> None:
        """
        用途：初始化配置服务，使用 AppConfig 数据类管理配置并尝试从本地加载。
        """
        # 1. 初始化默认配置对象
        self._config: AppConfig = AppConfig()
        
        self.password_hash: str = "" # 缓存哈希后的密码

        # 配置变更观察者回调列表，供其他模块以观察者方式监听配置更新
        self._change_callbacks: List[Callable[[Dict[str, Any]], None]] = []
        
        # 2. 配置文件路径
        runtime_path = Utils.get_runtime_path()
        self.config_path: str = os.path.join(runtime_path, 'setting.json')
        
        self._load_config()

    def get_config(self) -> AppConfig:
        """
        用途：获取当前的配置对象。
        返回值：AppConfig 实例。
        """
        return self._config

    def get_album_thumbnail_size(self) -> int:
        """
        用途说明：获取全系统统一的相册缩略图最大边长，并兜底校正旧配置中的非法值。
        入参说明：无。
        返回值说明：int - 有效的缩略图最大边长（像素），非法值回退为 256。
        """
        value: Any = self._config.album.thumbnail_size
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return 256
        return value

    def get_album_face_similarity_threshold(self) -> float:
        """
        用途说明：读取人物自动匹配的余弦相似度阈值，并兜底校正旧配置中的非法值。
        入参说明：无。
        返回值说明：float - 有效的相似度阈值，非法值回退为默认值 0.55。
        """
        value: Any = self._config.album.face_similarity_threshold
        if not self.is_valid_face_similarity_threshold(value):
            return DEFAULT_FACE_SIMILARITY_THRESHOLD
        return float(value)

    def _load_config(self) -> None:
        """
        用途：从本地 JSON 文件中加载配置信息。
        """
        if not os.path.exists(self.config_path):
            self.save_config()
            LogUtils.info("--------------------------------------------------")
            LogUtils.info(t('config_not_found_auto_gen', path=self.config_path))
            LogUtils.info(t('config_please_modify_and_restart'))
            LogUtils.info("--------------------------------------------------")
            sys.exit(0)

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                loaded_json = json.load(f)
            
            # 将加载的 JSON 数据映射回数据类
            self._parse_and_merge_config(loaded_json)

            # 校正登录锁定参数，保证最小值为 1（旧版本曾允许 <=0 表示禁用）
            self._normalize_security_params()

            # 校正时区偏移参数，非法时回退默认东八区
            self._normalize_timezone_offset()

            # 校正日志保留天数，非法时回退默认 30 天
            self._normalize_log_retention()

            # 校正相册缩略图尺寸，非法时回退默认 256 像素
            self._normalize_album_thumbnail_size()

            # 校正人物自动匹配相似度，非法时回退默认 0.55
            self._normalize_album_face_similarity_threshold()

            # 加载后立即缓存哈希值
            self._cache_password_hash()
            
        except Exception as e:
            LogUtils.error(t('config_load_error', error=str(e)))
            sys.exit(1)

    def _parse_and_merge_config(self, loaded_json: Dict[str, Any]) -> None:
        """
        用途：将从 JSON 解析出的字典数据合并到 AppConfig 数据类中。
        入参：loaded_json: 从文件读取的配置字典。
        """
        if not isinstance(loaded_json, dict):
            return

        for json_key, attr_name in self._SECTION_MAPPING.items():
            section_data = loaded_json.get(json_key)
            if isinstance(section_data, dict):
                target_obj = getattr(self._config, attr_name)
                # 使用字典数据更新对应的 dataclass 字段
                for key, value in section_data.items():
                    if hasattr(target_obj, key):
                        setattr(target_obj, key, value)

        # 旧版缩略图尺寸存放在 FILE_REPOSITORY 中；相册段尚未显式配置时迁移到 ALBUM，并重写文件清除旧字段。
        legacy_repository: Any = loaded_json.get('FILE_REPOSITORY')
        legacy_album: Any = loaded_json.get('ALBUM')
        if isinstance(legacy_repository, dict) and isinstance(legacy_album, dict) \
                and 'thumbnail_size' not in legacy_album and 'thumbnail_size' in legacy_repository:
            legacy_size: Any = legacy_repository.get('thumbnail_size')
            if not isinstance(legacy_size, bool) and isinstance(legacy_size, int) and legacy_size > 0:
                self._config.album.thumbnail_size = legacy_size
                self.save_config()
                LogUtils.info(t('config_thumbnail_size_migrated', size=legacy_size))

    def _normalize_security_params(self) -> None:
        """
        用途：加载配置后校正登录锁定参数，保证锁定次数与锁定时长最小为 1。
        说明：旧版本允许以 <=0 表示禁用锁定，现已不允许；发现非法值时自动调整为 1 并持久化。
        入参说明：无
        返回值说明：无
        """
        user_data = self._config.user_data
        changed: bool = False
        for attr_name in ('login_max_attempts', 'login_lockout_minutes'):
            value = getattr(user_data, attr_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                setattr(user_data, attr_name, 1)
                changed = True
        if changed:
            self.save_config()
            LogUtils.info(t('config_security_params_normalized',
                            attempts=user_data.login_max_attempts,
                            minutes=user_data.login_lockout_minutes))

    def _normalize_timezone_offset(self) -> None:
        """
        用途说明：加载配置后校正时区偏移参数，非法值回退为默认东八区（480 分钟）并持久化。
        入参说明：无
        返回值说明：无
        """
        user_data = self._config.user_data
        value = user_data.timezone_offset_minutes
        if isinstance(value, bool) or not isinstance(value, int) \
                or value < MIN_TIMEZONE_OFFSET_MINUTES or value > MAX_TIMEZONE_OFFSET_MINUTES:
            user_data.timezone_offset_minutes = DEFAULT_TIMEZONE_OFFSET_MINUTES
            self.save_config()
            LogUtils.info(t('config_timezone_normalized',
                            offset=DEFAULT_TIMEZONE_OFFSET_MINUTES))

    def _normalize_log_retention(self) -> None:
        """
        用途说明：加载配置后校正日志保留天数，None 表示永久保留；非法值回退默认 30 天并持久化。
        入参说明：无
        返回值说明：无
        """
        log_management = self._config.log_management
        value = log_management.retention_days
        if value is None:
            return
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            log_management.retention_days = 30
            self.save_config()
            LogUtils.info(t('config_log_retention_normalized', days=30))

    def _normalize_album_thumbnail_size(self) -> None:
        """
        用途说明：加载配置后校正相册缩略图最大边长，非法时回退为 256 像素并持久化。
        入参说明：无。
        返回值说明：无。
        """
        value: Any = self._config.album.thumbnail_size
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            self._config.album.thumbnail_size = 256
            self.save_config()
            LogUtils.info(t('config_thumbnail_size_normalized', size=256))

    def _normalize_album_face_similarity_threshold(self) -> None:
        """
        用途说明：加载配置后校正人物自动匹配相似度，非法时回退默认值并持久化。
        入参说明：无。
        返回值说明：无。
        """
        value: Any = self._config.album.face_similarity_threshold
        if not self.is_valid_face_similarity_threshold(value):
            self._config.album.face_similarity_threshold = DEFAULT_FACE_SIMILARITY_THRESHOLD
            self.save_config()
            LogUtils.info(t('config_face_similarity_normalized', value=DEFAULT_FACE_SIMILARITY_THRESHOLD))

    @staticmethod
    def is_valid_face_similarity_threshold(value: Any) -> bool:
        """
        用途说明：判断人物自动匹配相似度是否合法，拒绝布尔值、非数字、非有限值及越界值。
        入参说明：value - 来自设置接口或配置文件的待校验值。
        返回值说明：bool - 位于 0.10 到 1.00 之间时返回 True。
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        number: float = float(value)
        return math.isfinite(number) and MIN_FACE_SIMILARITY_THRESHOLD <= number <= MAX_FACE_SIMILARITY_THRESHOLD

    @staticmethod
    def _is_valid_timezone_offset(value: Any) -> bool:
        """
        用途说明：判断时区偏移参数是否合法（必须为 -720 到 840 之间的整数分钟，布尔值视为非法）。
        入参说明：value: 待校验的时区偏移值，来自更新请求的 user_data 段。
        返回值说明：bool，合法返回 True，否则返回 False。
        """
        return isinstance(value, int) and not isinstance(value, bool) \
            and MIN_TIMEZONE_OFFSET_MINUTES <= value <= MAX_TIMEZONE_OFFSET_MINUTES

    @staticmethod
    def _is_valid_security_param(value: Any) -> bool:
        """
        用途：判断单个登录锁定参数是否合法（必须为不小于 1 的整数，布尔值视为非法）。
        入参说明：value: 待校验的参数值，来自更新请求的 user_data 段。
        返回值说明：bool，合法返回 True，否则返回 False。
        """
        return isinstance(value, int) and not isinstance(value, bool) and value >= 1

    @staticmethod
    def _is_valid_log_retention(value: Any) -> bool:
        """
        用途说明：判断日志保留天数是否合法（None 表示永久保留；否则必须为不小于 1 的整数）。
        入参说明：value: 待校验的日志保留天数，来自更新请求的 log_management 段。
        返回值说明：bool，合法返回 True，否则返回 False。
        """
        if value is None:
            return True
        return isinstance(value, int) and not isinstance(value, bool) and value >= 1

    @staticmethod
    def _is_valid_stored_hash(stored: str) -> bool:
        """
        用途：校验密码密文是否为合法的存储格式（pbkdf2_sha256$迭代次数$盐hex$哈希hex）。
        入参说明：stored: 从 setting.json 读到的密码字段值。
        返回值说明：bool - 格式合法返回 True，否则返回 False。
        """
        parts: List[str] = stored.split('$')
        if len(parts) != 4 or parts[0] != ALGORITHM or not parts[1].isdigit():
            return False
        hex_chars: str = '0123456789abcdefABCDEF'
        salt_hex: str = parts[2]
        dk_hex: str = parts[3]
        if not salt_hex or not dk_hex or len(salt_hex) % 2 != 0 or len(dk_hex) % 2 != 0:
            return False
        return all(c in hex_chars for c in salt_hex + dk_hex)

    def apply_password_reset(self) -> None:
        """
        用途：密码恢复通道——setting.json 中的密码字段发生变化时，据此重设初始管理员的密码。
        说明：须在userService.init_admin_user() 之后调用（启动阶段），规则如下：
            - 空值：不处理（凭据由 users 表管理）；
            - 明文：先 SHA-256 再加盐慢哈希，重设初始管理员密码，并把文件中的明文替换为密文；
            - 密文且与管理员当前密码不同：视为重设的新密码，直接应用；
            - 密文且与管理员当前密码相同：不处理；
            - 密文格式非法：记录错误并忽略，不应用；
            - 尚无管理员（首次运行）：沿用旧迁移行为，把明文哈希化留存供初始管理员种子使用。
        入参说明：无
        返回值说明：无
        """
        value: str = self._config.user_data.password
        if not value:
            return

        # 确定目标密文：明文转为加盐慢哈希；密文校验格式后直接使用
        if is_hashed(value):
            if not self._is_valid_stored_hash(value):
                LogUtils.error(t('config_password_reset_invalid'))
                return
            target_hash: str = value
        else:
            client_hash: str = hashlib.sha256(value.encode('utf-8')).hexdigest()
            target_hash = hash_password(client_hash)

        # 延迟导入避免与用户服务模块形成循环依赖
        from backend.user.user_service import userService
        admin: Optional[UserDBModel] = userService.get_first_admin()
        if admin is None:
            # 尚无管理员（首次运行）：把明文哈希化留存，供后续初始管理员种子使用
            if not is_hashed(value):
                self._config.user_data.password = target_hash
                self.save_config()
                LogUtils.info(t('config_password_migrated'))
            return

        if admin.password_hash == target_hash:
            # 密文与管理员当前密码一致，无需重设
            return

        if userService.reset_password_hash(admin.id, target_hash):
            # 重设成功后把文件中的密码替换为密文，避免明文遗留磁盘
            self._config.user_data.password = target_hash
            self.save_config()
            LogUtils.info(t('config_password_reset_applied', username=admin.username))

    def _cache_password_hash(self) -> None:
        """
        用途：缓存当前配置中的密码哈希值（存储字段本身即加盐哈希，直接缓存供登录校验使用）。
        入参说明：无
        返回值说明：无
        """
        self.password_hash = self._config.user_data.password

    def save_config(self) -> None:
        """
        用途：将当前内存中的配置持久化到磁盘，保持大写键名结构。
        """
        config_to_save = {}
        for json_key, attr_name in self._SECTION_MAPPING.items():
            # 获取对应的子配置对象并转为字典
            section_obj = getattr(self._config, attr_name)
            config_to_save[json_key] = asdict(section_obj)

        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(config_to_save, f, indent=4, ensure_ascii=False)
            self._cache_password_hash()
        except Exception as e:
            LogUtils.error(t('config_save_error', error=str(e)))

    def update_settings(self, data: Dict[str, Any], operator_name: str) -> bool:
        """
        用途：批量更新配置项并持久化。
        说明：登录锁定参数（login_max_attempts / login_lockout_minutes）必须为不小于 1 的整数，
        日志保留天数（log_management.retention_days）必须为不小于 1 的整数或 None（永久保留），
        相册缩略图尺寸（album.thumbnail_size）必须为正整数，
        人物自动匹配相似度（album.face_similarity_threshold）必须为 0.10 到 1.00 之间的有限数字，
        新增文件自动生成缩略图（album.auto_thumbnail_generation）必须为布尔值，任一非法则拒绝本次更新并返回 False。
        入参：data: 包含更新项的字典，其一级键名应与 AppConfig 字段名一致（如 'user_data', 'file_repository'）。
        入参：operator_name: 执行更新操作的用户。
        返回值：是否更新成功。
        """
        try:
            # 登录锁定参数校验：次数与时长必须为不小于 1 的整数，非法则整体拒绝更新
            user_section = data.get('user_data')
            if isinstance(user_section, dict):
                for param_key in ('login_max_attempts', 'login_lockout_minutes'):
                    if param_key in user_section and not self._is_valid_security_param(user_section[param_key]):
                        LogUtils.error(t('config_security_params_invalid',
                                         key=param_key, value=user_section[param_key]))
                        return False

                # 语言仅支持中英文，避免非法值清空后端翻译资源
                if 'language' in user_section and user_section['language'] not in ('zh', 'en'):
                    LogUtils.error(t('config_language_invalid', value=user_section['language']))
                    return False

                # 时区偏移校验：必须为 -720 到 840 之间的整数分钟
                if 'timezone_offset_minutes' in user_section \
                        and not self._is_valid_timezone_offset(user_section['timezone_offset_minutes']):
                    LogUtils.error(t('config_timezone_invalid',
                                     value=user_section['timezone_offset_minutes']))
                    return False

            # 日志保留天数校验：None 表示永久保留，否则必须为不小于 1 的整数
            log_section = data.get('log_management')
            if isinstance(log_section, dict) and 'retention_days' in log_section \
                    and not self._is_valid_log_retention(log_section['retention_days']):
                LogUtils.error(t('config_log_retention_invalid',
                                 value=log_section['retention_days']))
                return False

            # 相册缩略图尺寸必须为正整数，避免生成器接收到非法尺寸
            album_section = data.get('album')
            if isinstance(album_section, dict) and 'thumbnail_size' in album_section:
                thumbnail_size: Any = album_section.get('thumbnail_size')
                if isinstance(thumbnail_size, bool) or not isinstance(thumbnail_size, int) or thumbnail_size <= 0:
                    LogUtils.error(t('album_thumbnail_size_invalid', value=thumbnail_size))
                    return False

            # 人物自动匹配相似度必须为有限数字，避免错误配置导致不同人物被大量合并
            if isinstance(album_section, dict) and 'face_similarity_threshold' in album_section:
                face_similarity_threshold: Any = album_section.get('face_similarity_threshold')
                if not self.is_valid_face_similarity_threshold(face_similarity_threshold):
                    LogUtils.error(t('album_face_similarity_threshold_invalid',
                                     value=face_similarity_threshold,
                                     min=MIN_FACE_SIMILARITY_THRESHOLD,
                                     max=MAX_FACE_SIMILARITY_THRESHOLD))
                    return False

            # 新增文件自动生成缩略图仅接受布尔值，避免字符串被误判为开启
            if isinstance(album_section, dict) and 'auto_thumbnail_generation' in album_section:
                auto_thumbnail_generation: Any = album_section.get('auto_thumbnail_generation')
                if not isinstance(auto_thumbnail_generation, bool):
                    LogUtils.error(t('album_auto_thumbnail_generation_invalid', value=auto_thumbnail_generation))
                    return False

            old_language: str = self._config.user_data.language
            
            # 自动遍历 AppConfig 的所有字段进行更新
            for field_info in fields(AppConfig):
                section_name = field_info.name
                section_data = data.get(section_name)
                
                if isinstance(section_data, dict):
                    target_obj = getattr(self._config, section_name)
                    for key, value in section_data.items():
                        # 用户凭据已统一由 users 表管理，设置接口不再接受用户名/密码变更
                        if section_name == 'user_data' and key in ('username', 'password'):
                            continue
                        if hasattr(target_obj, key):
                            setattr(target_obj, key, value)

            new_language: str = self._config.user_data.language
            if old_language != new_language:
                I18nUtils.reload(new_language)
                LogUtils.info(f"Language changed from {old_language} to {new_language}, i18n reloaded.")

            self.save_config()
            LogUtils.info(t('config_updated_log', user=operator_name))
            self._notify_change(data)
            return True
        except Exception as e:
            LogUtils.error(t('config_update_logic_error', error=str(e)))
            return False

    def register_change_callback(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        """
        用途：注册配置变更回调，供其他模块以观察者方式监听配置更新，避免设置模块反向依赖业务模块。
        入参：callback: 回调函数，接收本次更新的配置字典 data。
        返回值：无。
        """
        self._change_callbacks.append(callback)

    def _notify_change(self, data: Dict[str, Any]) -> None:
        """
        用途：通知所有已注册的配置变更回调。单个回调异常不影响其他回调及主流程。
        入参：data: 本次更新的配置字典。
        返回值：无。
        """
        for callback in self._change_callbacks:
            try:
                callback(data)
            except Exception as e:
                LogUtils.error(t('config_change_callback_error', error=str(e)))

# 实例化单例
settingService = SettingService()
