"""图像处理工具：真实内容校验、EXIF 方向校正与元数据清理、缩略图、
以及模拟热力图 / 分割图的合成。

重要说明：
- 后端校验真实图像内容（Pillow 解码），不仅看扩展名。
- 限制解码后像素规模，防御解压炸弹。
- 校正方向后再重新绘制图像，从而清除非必要 EXIF；但像素内可能含身份文字，
  EXIF 清理≠完整脱敏，因此不宣称已自动完成全部脱敏。
- 合成热力图/分割图仅用于界面演示，调用方必须标记 is_mock。
"""

from __future__ import annotations

import colorsys
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

ALLOWED_FORMATS = {"JPEG", "PNG"}
FORMAT_TO_MIME = {"JPEG": "image/jpeg", "PNG": "image/png"}
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png"}


class ImageValidationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def open_and_validate(data: bytes, max_pixels: int) -> tuple[Image.Image, str, str]:
    """校验并解码图片，返回 (RGB 图像, mime, 扩展名对应的存储格式)。"""
    if not data:
        raise ImageValidationError("empty_file", "上传文件为空。")
    try:
        probe = Image.open(io.BytesIO(data))
        probe.verify()  # 完整性校验，能发现伪造/损坏文件
    except Exception:
        raise ImageValidationError("invalid_image", "文件不是有效的图片或已损坏。")

    # verify() 会关闭图像，需重新打开
    try:
        im = Image.open(io.BytesIO(data))
        fmt = (im.format or "").upper()
    except Exception:
        raise ImageValidationError("invalid_image", "文件不是有效的图片或已损坏。")

    if fmt not in ALLOWED_FORMATS:
        raise ImageValidationError("unsupported_format", "仅支持 JPG、JPEG、PNG 格式的眼底彩照。")

    width, height = im.size
    if width <= 0 or height <= 0:
        raise ImageValidationError("invalid_image", "图片尺寸无效。")
    if width * height > max_pixels:
        raise ImageValidationError(
            "image_too_large",
            f"图片分辨率过大（{width}×{height}），超过单图上限 {max_pixels} 像素。",
        )
    im = im.convert("RGB")
    return im, FORMAT_TO_MIME[fmt], fmt


def correct_and_clean(im: Image.Image) -> Image.Image:
    """按 EXIF 方向校正，并重新绘制以清除 EXIF/元数据。"""
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    return clean


def save_jpeg(im: Image.Image, path: Path, quality: int = 90) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format="JPEG", quality=quality, optimize=True)


def make_thumbnail(im: Image.Image, max_size: int = 360) -> Image.Image:
    thumb = im.copy()
    thumb.thumbnail((max_size, max_size), Image.LANCZOS)
    return thumb


def _jet(value: float) -> tuple[int, int, int]:
    """简易热力色带：蓝(低) → 绿 → 黄 → 红(高)。"""
    value = max(0.0, min(1.0, value))
    h = (1.0 - value) * 0.66  # 0.66≈蓝, 0=红
    r, g, b = colorsys.hsv_to_rgb(h, 1.0, 1.0)
    return int(r * 255), int(g * 255), int(b * 255)


def generate_heatmap(
    size: tuple[int, int],
    out_path: Path,
    hotspot: tuple[float, float] = (0.34, 0.5),
    radius: float = 0.22,
) -> None:
    """生成与原图同尺寸的模拟热力图（RGBA PNG）。

    对齐说明：输出画布与原始图像尺寸完全一致，变换为单位矩阵，
    前端以相同画布叠加即可正确对齐。
    """
    w, h = size
    scale = max(1, int(max(w, h) / 512))
    sw, sh = max(1, w // scale), max(1, h // scale)

    mask = Image.new("L", (sw, sh), 0)
    draw = ImageDraw.Draw(mask)
    cx, cy = int(hotspot[0] * sw), int(hotspot[1] * sh)
    r = int(radius * min(sw, sh))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(1, int(r * 0.9))))

    heat = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    px = heat.load()
    mpx = mask.load()
    for y in range(sh):
        for x in range(sw):
            v = mpx[x, y] / 255.0
            if v <= 0.02:
                continue
            rr, gg, bb = _jet(v)
            px[x, y] = (rr, gg, bb, int(205 * min(1.0, v * 1.2)))

    heat = heat.resize((w, h), Image.BILINEAR)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    heat.save(out_path, format="PNG")


def generate_segmentation(
    size: tuple[int, int],
    out_path: Path,
    center: tuple[float, float] = (0.34, 0.5),
    radius: float = 0.14,
) -> None:
    """生成模拟视盘分割叠加图（RGBA PNG），与原图同尺寸。"""
    w, h = size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    cx, cy = int(center[0] * w), int(center[1] * h)
    r = int(radius * min(w, h))
    # 环形（外圈椭圆轮廓）
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 200, 180, 230), width=max(2, r // 20))
    # 内圈（杯盘示意）
    r2 = int(r * 0.6)
    draw.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=(255, 210, 60, 210), width=max(2, r2 // 16))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(out_path, format="PNG")


def generate_placeholder_fundus(size: tuple[int, int] = (1024, 1024)) -> Image.Image:
    """生成合成的"眼底彩照风格"占位图，用于示例报告。

    这是自制的合成示意素材，不是真实患者照片，也不代表任何真实病灶。
    """
    w, h = size
    bg = Image.new("RGB", (w, h), (18, 22, 28))
    draw = ImageDraw.Draw(bg)
    # 圆形视网膜区域
    margin = int(min(w, h) * 0.06)
    draw.ellipse([margin, margin, w - margin, h - margin], fill=(196, 108, 70))
    draw.ellipse(
        [margin + 20, margin + 20, w - margin - 20, h - margin - 20],
        fill=(214, 122, 82),
    )
    # 视盘（偏左侧亮区）
    dcx, dcy = int(w * 0.33), int(h * 0.5)
    dr = int(min(w, h) * 0.075)
    draw.ellipse([dcx - dr, dcy - dr, dcx + dr, dcy + dr], fill=(240, 220, 170))
    # 模拟血管（贝塞尔风格折线）
    vessel = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vessel)
    vessel_lines = [
        [(dcx, dcy), (int(w * 0.5), int(h * 0.42)), (int(w * 0.72), int(h * 0.36)), (w - margin, int(h * 0.3))],
        [(dcx, dcy), (int(w * 0.5), int(h * 0.58)), (int(w * 0.72), int(h * 0.66)), (w - margin, int(h * 0.72))],
        [(dcx, dcy), (int(w * 0.42), int(h * 0.3)), (int(w * 0.4), int(h * 0.16))],
        [(dcx, dcy), (int(w * 0.42), int(h * 0.7)), (int(w * 0.4), int(h * 0.86))],
    ]
    for line in vessel_lines:
        vd.line(line, fill=(150, 40, 40, 180), width=max(2, int(min(w, h) * 0.006)), joint="curve")
    vessel = vessel.filter(ImageFilter.GaussianBlur(radius=1.2))
    bg = Image.alpha_composite(bg.convert("RGBA"), vessel).convert("RGB")
    # 轻微暗角
    vignette = Image.new("L", (w, h), 0)
    vgd = ImageDraw.Draw(vignette)
    vgd.ellipse([0, 0, w, h], fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=int(min(w, h) * 0.12)))
    black = Image.new("RGB", (w, h), (0, 0, 0))
    bg = Image.composite(bg, black, vignette)
    return bg
