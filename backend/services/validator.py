from itertools import groupby
from pathlib import Path

from PIL import Image, ImageOps


class InvalidImage(ValueError):
    pass


def fit_size(size: tuple[int, int], max_side: int) -> tuple[int, int]:
    scale = max_side / max(size)
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def load_image(path: Path, max_pixels: int, *, allow_jpeg=False) -> tuple[Image.Image, str]:
    formats = {"PNG", "JPEG"} if allow_jpeg else {"PNG"}
    label = "PNG 或 JPG" if allow_jpeg else "PNG"
    try:
        with Image.open(path) as image:
            image_format = image.format
            if image_format not in formats:
                raise InvalidImage(f"真实文件格式为 {image_format}，需要 {label}")
            if image.width * image.height > max_pixels:
                raise InvalidImage(f"解码像素数超过 {max_pixels:,} 上限")
            if getattr(image, "is_animated", False):
                raise InvalidImage("动态 PNG 无法作为单张静态素材")
            image.verify()
        with Image.open(path) as image:
            oriented = ImageOps.exif_transpose(image) if image_format == "JPEG" else image
            return oriented.convert("RGBA"), image_format
    except InvalidImage:
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidImage(f"无法解码有效 {label}（{exc}）") from exc


def _gray_tone(pixel: tuple[int, int, int, int]) -> int | None:
    red, green, blue, alpha = pixel
    channels = (red, green, blue)
    if alpha < 250 or min(channels) < 130 or max(channels) - min(channels) > 7:
        return None
    return round(sum(channels) / 12) * 4


def _alternating_runs(pixels) -> bool:
    runs = [(tone, sum(1 for _ in run)) for tone, run in groupby(pixels, _gray_tone)]
    # The endpoints can land in the middle of a square or against the subject.
    for start in range(1, len(runs) - 6):
        segment = runs[start:start + 6]
        tones = [tone for tone, _ in segment]
        lengths = [length for _, length in segment]
        if None in tones or max(lengths) - min(lengths) > max(1, min(lengths) * 0.15):
            continue
        light, dark = tones[::2], tones[1::2]
        if (max(light) - min(light) <= 4 and max(dark) - min(dark) <= 4
                and abs(light[0] - dark[0]) >= 12):
            return True
    return False


def has_checkerboard(image: Image.Image) -> bool:
    """Flag periodic gray squares in both directions near the image edges."""
    with image.resize(fit_size(image.size, min(512, max(image.size))), Image.Resampling.NEAREST) as sample:
        pixels = sample.load()
        width, height = sample.size

        def positions(size):
            edge = {int((size - 1) * n / 100) for n in (0, 2, 5, 10, 15, 20, 25)}
            return edge | {size - 1 - n for n in edge}

        return (
            sum(_alternating_runs(pixels[x, y] for x in range(width)) for y in positions(height)) >= 2
            and sum(_alternating_runs(pixels[x, y] for y in range(height)) for x in positions(width)) >= 2
        )


def transparency_metrics(image: Image.Image, alpha: Image.Image, *, allow_opaque=False) -> dict:
    width, height = image.size
    total = width * height
    histogram = alpha.histogram()
    zero = histogram[0]
    opaque = histogram[255]
    if zero == total:
        raise InvalidImage("图片完全透明，没有可见主体")
    checkerboard = has_checkerboard(image)
    if opaque == total and not allow_opaque:
        if checkerboard:
            raise InvalidImage("图片没有透明像素，疑似内嵌棋盘格，需人工核对来源")
        raise InvalidImage("图片没有透明区域")

    edges = [(0, 0, width, 1)]
    if height > 1:
        edges.append((0, height - 1, width, height))
    if height > 2:
        edges.append((0, 1, 1, height - 1))
        if width > 1:
            edges.append((width - 1, 1, width, height - 1))
    edge_pixels = sum((right - left) * (bottom - top) for left, top, right, bottom in edges)
    edge_zero = 0
    for box in edges:
        with alpha.crop(box) as edge:
            edge_zero += edge.histogram()[0]

    left, top, right, bottom = alpha.getbbox()
    return {
        "transparent_ratio": zero / total,
        "semi_transparent_ratio": (total - zero - opaque) / total,
        "opaque_ratio": opaque / total,
        "alpha_bbox": [left, top, right, bottom],
        "subject_width": right - left,
        "subject_height": bottom - top,
        "subject_area_ratio": (total - zero) / total,
        "edge_transparent_ratio": edge_zero / edge_pixels,
        "checkerboard_suspect": checkerboard,
        "transparency_anomaly": checkerboard or not zero or not opaque or zero / total < 0.02,
    }
