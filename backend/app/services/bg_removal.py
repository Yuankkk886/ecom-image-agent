"""抠图服务：把商品从原图中分离（透明底），为局部重绘做准备。"""
from pathlib import Path

from PIL import Image


def remove_background(image_path: Path, out_path: Path) -> Path:
    """
    使用 rembg 本地抠图（CPU 可跑，首次运行会下载模型）。
    不想依赖 rembg 的话，可替换为抠图 API（TODO）。
    """
    try:
        from rembg import remove
    except ImportError:
        raise RuntimeError("缺少 rembg，请先安装：pip install rembg")

    with Image.open(image_path) as img:
        out = remove(img)  # RGBA（透明底）
        out.save(out_path)
    return out_path
