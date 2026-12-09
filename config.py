class GlobalConfig:
    """
    用途说明：系统全局静态配置类，统一管理前后端服务端口及基础路径。
    """
    # 系统统一运行端口 (前后端共用)
    SYSTEM_PORT: int = 5000
    APP_VERSION: str = '1.1.10'
    SERVICE_CONTROL_STOP_TIMEOUT: float = 10.0
    SERVICE_CONTROL_START_TIMEOUT: float = 60.0
    SERVICE_CONTROL_HEALTH_PATH: str = '/api/system/version'
