"""全局配置：从环境变量 / .env 读取。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "电商生图 Agent"

    # ===== 账户与权限（MVP：配置式管理员/员工账户）=====
    auth_secret: str = "change-this-auth-secret-before-production"
    session_ttl_days: int = 7
    cookie_secure: bool = False
    admin_username: str = "admin"
    admin_password: str = "Admin@123456"
    admin_display_name: str = "管理员"
    employee_username: str = "employee"
    employee_password: str = "Employee@123456"
    employee_display_name: str = "员工"

    # 默认对话模型：推荐使用 provider:model；为兼容旧配置，裸模型名会按 DeepSeek 解析
    llm_model: str = "deepseek-v4-flash"

    # ===== 多 LLM 供应商（均为 OpenAI 兼容接口）=====
    # 每个 *_MODELS 用英文逗号分隔，可配置多个模型；前端会按供应商分组展示
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_models: str = "deepseek-v4-flash,deepseek-chat"

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_models: str = "gpt-4.1-mini,gpt-4.1"

    # 通义千问：使用 DashScope 的 OpenAI 兼容接口；未单独配置时复用 IMAGE_API_KEY
    dashscope_api_key: str = ""
    dashscope_llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    dashscope_models: str = "qwen-plus,qwen-max"

    moonshot_api_key: str = ""
    moonshot_base_url: str = "https://api.moonshot.cn/v1"
    moonshot_models: str = "moonshot-v1-8k"

    zhipu_api_key: str = ""
    zhipu_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    zhipu_models: str = "glm-4-flash"

    siliconflow_api_key: str = ""
    siliconflow_base_url: str = "https://api.siliconflow.cn/v1"
    siliconflow_models: str = "deepseek-ai/DeepSeek-V3"

    # 自定义 OpenAI 兼容供应商（例如火山方舟、OpenRouter、本地 vLLM/Ollama）
    custom_llm_api_key: str = ""
    custom_llm_base_url: str = ""
    custom_llm_models: str = ""
    custom_llm_label: str = "自定义兼容接口"

    # 生图服务
    image_api_key: str = ""
    image_base_url: str = "https://dashscope.aliyuncs.com"
    image_model: str = "qwen-image-2.0"
    # 图像编辑（保留商品换背景）
    image_edit_model: str = "qwen-image-2.0"
    # 视觉识别（商品描述）
    vision_model: str = "qwen3-vl-plus"
    # 商品一致性审图模型：优先使用更强模型，不可用时自动回退 VISION_MODEL
    vision_review_model: str = "qwen3-vl-plus"

    # 语音识别（ASR，阿里云百炼，按音频秒数计费）
    asr_model: str = "qwen-audio-3.0-asr-flash"

    # 知识库（RAG）检索阈值（0~1）：真匹配才注入提示词；按实测分数分布校准，当前数据建议 0.6
    kb_threshold: float = 0.6

    # 长期记忆（跨会话偏好）：上限条数 / 长对话摘要触发阈值 / 摘要后保留的原文条数
    memory_max: int = 50
    memory_summary_threshold: int = 24
    memory_summary_keep: int = 12

    # 存储（redis / sqlite，Redis 不可用时自动回退 sqlite）
    storage_backend: str = "redis"
    redis_url: str = "redis://127.0.0.1:6379/0"

    # 文件目录
    upload_dir: str = "uploads"
    output_dir: str = "outputs"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
