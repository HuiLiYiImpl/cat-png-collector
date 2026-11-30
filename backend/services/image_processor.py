from math import ceil, sqrt
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from PIL import Image

from .deduplicator import perceptual_hashes, sha256_file
from .validator import fit_size, load_image, transparency_metrics

FORMAT_EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}


def _grade(long_edge: int) -> str:
    for minimum, grade in ((2000, "S"), (1200, "A"), (800, "B")):
        if long_edge >= minimum:
            return grade
    return "C"


def _prepare_art(original, has_alpha):
    with original.getchannel("A") as alpha:
        if not has_alpha:
            width, height = original.size
            image = Image.new("RGB", original.size, "white")
            image.paste(original, mask=alpha)
            metrics = {
                "transparent_ratio": 0, "semi_transparent_ratio": 0, "opaque_ratio": 1,
                "alpha_bbox": [0, 0, width, height], "subject_width": width, "subject_height": height,
                "subject_area_ratio": 1, "edge_transparent_ratio": 0, "checkerboard_suspect": False,
                "transparency_anomaly": False,
            }
            return image, metrics, perceptual_hashes(image, image)
        metrics = transparency_metrics(original, alpha)
    with original.crop(metrics["alpha_bbox"]) as subject:
        hashes = perceptual_hashes(original, subject)
        x, y = ceil(subject.width * 0.04), ceil(subject.height * 0.04)
        image = Image.new("RGBA", (subject.width + 2 * x, subject.height + 2 * y))
        image.paste(subject, (x, y))
    return image, metrics, hashes


def _save_webp(image, path, *, quality, alpha_quality=100, max_bytes=None):
    while True:
        image.save(path, lossless=False, quality=quality, alpha_quality=alpha_quality, method=4)
        size = path.stat().st_size
        if max_bytes is None or size <= max_bytes:
            return
        # Keep the encoder quality fixed and reduce the dimensions on high-detail images.
        factor = min(0.95, sqrt(max_bytes / size) * 0.97)
        edge = max(1, int(max(image.size) * factor))
        image.thumbnail((edge, edge), Image.Resampling.LANCZOS)


def process_image(source_path: Path, asset_id: str, storage_path: Path, max_pixels: int, *,
                  art_style=None, local_import=False) -> dict:
    original, image_format = load_image(source_path, max_pixels)
    # Local JPEG uploads without a mode have historically kept their background.
    art_style = art_style or ("full_art" if local_import and image_format == "JPEG" else "cutout")
    has_alpha = art_style == "cutout"
    extension = FORMAT_EXTENSIONS[image_format]
    paths = {
        "original_path": f"originals/{asset_id}.{extension}",
        "cropped_path": f"processed/{asset_id}.png",
        "webp_path": f"processed/{asset_id}.webp",
        "thumbnail_path": f"thumbnails/{asset_id}.webp",
    }
    if has_alpha:
        paths["alpha_path"] = f"processed/{asset_id}.alpha.png"
    destinations = {key: storage_path / value for key, value in paths.items()}
    committed = []
    try:
        with original, TemporaryDirectory(dir=storage_path) as temporary:
            for destination in destinations.values():
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    raise FileExistsError(destination)
            working = Path(temporary)
            staged = {key: working / value for key, value in paths.items()}
            for directory in {path.parent for path in staged.values()}:
                directory.mkdir()

            image, metrics, hashes = _prepare_art(original, has_alpha)
            with image:
                long_edge = 1200 if has_alpha else 1400
                image.thumbnail((long_edge, long_edge), Image.Resampling.LANCZOS)
                if has_alpha:
                    _save_webp(image, staged["webp_path"], quality=82, alpha_quality=90, max_bytes=350_000)
                else:
                    _save_webp(image, staged["webp_path"], quality=84, max_bytes=350_000)
                processed_size = image.size
                image.save(staged["cropped_path"])
                if has_alpha:
                    with image.getchannel("A") as alpha:
                        alpha.save(staged["alpha_path"])
                image.thumbnail((420, 420), Image.Resampling.LANCZOS)
                _save_webp(image, staged["thumbnail_path"], quality=75, max_bytes=24_000)
            copyfile(source_path, staged["original_path"])
            statistics = {
                "width": original.width,
                "height": original.height,
                "processed_width": processed_size[0],
                "processed_height": processed_size[1],
                "original_format": image_format,
                "artStyle": art_style,
                "hasAlpha": has_alpha,
                "grade": _grade(max(original.size)),
                "size_bytes": staged["original_path"].stat().st_size,
                "storage_bytes": sum(path.stat().st_size for path in staged.values()),
                "sha256": sha256_file(staged["original_path"]),
            }
            for key, destination in destinations.items():
                staged[key].replace(destination)
                committed.append(destination)
    except Exception:
        for path in committed:
            path.unlink(missing_ok=True)
        raise

    return {"alpha_path": None} | statistics | metrics | hashes | paths
