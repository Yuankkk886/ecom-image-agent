"""商品一致性：保留商品原样，替换背景/场景（基于 qwen-image-edit）。"""
from pathlib import Path
from typing import List

from .image_gen import edit_image


async def change_background(
    product_image: Path,
    scene: str,
    style: str = "",
    count: int = 1,
) -> List[bytes]:
    """
    保留商品、替换背景/场景。

    - product_image: 商品原图路径
    - scene: 目标场景描述，如"咖啡馆木桌""户外草地""极简白底棚拍"
    - style: 附加风格，如"暖色调"
    """
    instruction = f"将这张商品的背景替换为：{scene}"
    if style:
        instruction += f"，整体风格：{style}"
    instruction += "。商品本身保持完全不变（颜色、款式、角度、细节完全一致），电商产品摄影，光线自然，构图美观，输出高清大图。"
    return await edit_image(product_image.read_bytes(), instruction, count=count)
