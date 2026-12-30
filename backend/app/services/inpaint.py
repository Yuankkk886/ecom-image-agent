"""商品一致性：保留商品原样，替换背景/场景（基于 IMAGE_EDIT_MODEL，当前默认 qwen-image-2.0）。"""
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
    instruction = f"将这张商品的背景/环境替换为：{scene}"
    if style:
        instruction += f"，整体风格：{style}"
    instruction += (
        "。只允许修改商品以外的背景和环境，商品主体不得改动。"
        "必须保持商品轮廓、形状、比例、数量、颜色、款式、拍摄角度、材质、纹理、"
        "Logo、品牌文字、图案及全部细节与原图完全一致；不得新增、删除、替换或重绘任何商品部件。"
        "背景需与商品的光照、透视和阴影自然协调，电商产品摄影质感，构图美观，输出高清大图。"
    )
    return await edit_image(product_image.read_bytes(), instruction, count=count)
