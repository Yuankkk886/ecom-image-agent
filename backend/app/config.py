"""全局配置：从环境变量 / .env 读取。"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "电商生图 Agent"

    # LLM（提示词生成）
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-v4-flash"

    # 生图服务
    image_api_key: str = ""
    image_base_url: str = "https://dashscope.aliyuncs.com"
    image_model: str = "qwen-image-2.0"
    # 图像编辑（保留商品换背景）
    image_edit_model: str = "qwen-image-edit"
    # 视觉识别（商品描述）
    vision_model: str = "qwen3-vl-flash"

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
