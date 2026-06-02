"""
配置文件 - 集中管理所有配置项

从环境变量或.env文件读取配置
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 加载.env文件
env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    load_dotenv(env_path)


class Settings:
    """应用配置"""

    # 项目路径
    BASE_DIR = Path(__file__).parent.parent
    DATA_DIR = BASE_DIR / "data"
    MODELS_DIR = BASE_DIR / "models"
    OUTPUT_DIR = BASE_DIR / "output"

    # 云端API配置
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    ALIYUN_ACCESS_KEY_ID = os.getenv("ALIYUN_ACCESS_KEY_ID", "")
    ALIYUN_ACCESS_KEY_SECRET = os.getenv("ALIYUN_ACCESS_KEY_SECRET", "")
    ALIYUN_ENDPOINT = os.getenv("ALIYUN_ENDPOINT", "ocr.cn-shanghai.aliyuncs.com")

    TENCENT_SECRET_ID = os.getenv("TENCENT_SECRET_ID", "")
    TENCENT_SECRET_KEY = os.getenv("TENCENT_SECRET_KEY", "")

    # 模型配置
    USE_LOCAL_MODEL = os.getenv("USE_LOCAL_MODEL", "true").lower() == "true"
    LOCAL_MODEL_PATH = os.getenv("LOCAL_MODEL_PATH", "Qwen/Qwen2-VL-4B-Instruct-AWQ")
    CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.7"))
    TEXT_RATIO_THRESHOLD = float(os.getenv("TEXT_RATIO_THRESHOLD", "0.1"))

    # 处理配置
    BATCH_SIZE = int(os.getenv("BATCH_SIZE", "1"))
    MAX_PAGES_PER_PDF = int(os.getenv("MAX_PAGES_PER_PDF", "100"))

    @classmethod
    def ensure_dirs(cls):
        """确保必要目录存在"""
        cls.DATA_DIR.mkdir(exist_ok=True)
        cls.MODELS_DIR.mkdir(exist_ok=True)
        cls.OUTPUT_DIR.mkdir(exist_ok=True)

    @classmethod
    def is_cloud_configured(cls) -> bool:
        """检查是否配置了至少一个云端API"""
        return bool(
            cls.OPENAI_API_KEY or
            (cls.ALIYUN_ACCESS_KEY_ID and cls.ALIYUN_ACCESS_KEY_SECRET) or
            (cls.TENCENT_SECRET_ID and cls.TENCENT_SECRET_KEY)
        )


# 初始化目录
Settings.ensure_dirs()
