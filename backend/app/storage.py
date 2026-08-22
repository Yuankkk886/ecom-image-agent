"""文件存储：上传文件与结果图片的读写。"""
import shutil
import uuid
from pathlib import Path

from .config import settings

UPLOAD_DIR = Path(settings.upload_dir)
OUTPUT_DIR = Path(settings.output_dir)


def init_dirs() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def save_upload(file) -> Path:
    """保存上传的商品图，返回路径。file 为 Starlette UploadFile。"""
    suffix = Path(file.filename or "product.png").suffix or ".png"
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    with path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return path


def save_output(data: bytes, suffix: str = ".png") -> Path:
    """保存生图结果，返回路径。"""
    path = OUTPUT_DIR / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def save_product(data: bytes, suffix: str = ".png") -> Path:
    """保存上传的商品图（用于 Agent 会话），返回路径。"""
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path
