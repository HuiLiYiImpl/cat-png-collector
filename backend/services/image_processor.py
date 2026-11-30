from math import ceil
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from PIL import Image

from .deduplicator import perceptual_hashes, sha256_file
from .validator import load_image, transparency_metrics


def _grade(long_edge: int) -> str:
    for minimum, grade in ((2000, "S"), (1200, "A"), (800, "B")):
        if long_edge >= minimum:
            return grade
    return "C"


def process_image(source_path: Path, asset_id: str, storage_path: Path, max_pixels: int, *, allow_jpeg=False) -> dict:
    original, image_format = load_image(source_path, max_pixels, allow_jpeg=allow_jpeg)
    is_jpeg = image_format == "JPEG"
    extension = "jpg" if is_jpeg else "png"
    paths = {
        "original_path": f"originals/{asset_id}.{extension}",
        "cropped_path": f"processed/{asset_id}.png",
        "webp_path": f"processed/{asset_id}.webp",
        "thumbnail_path": f"thumbnails/{asset_id}.webp",
        "alpha_path": f"processed/{asset_id}.alpha.png",
    }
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

            with original.getchannel("A") as alpha:
                metrics = transparency_metrics(original, alpha, allow_opaque=is_jpeg)
            with original.crop(metrics["alpha_bbox"]) as subject:
                hashes = perceptual_hashes(original, subject)
                margin_x = 0 if is_jpeg else ceil(subject.width * 0.04)
                margin_y = 0 if is_jpeg else ceil(subject.height * 0.04)
                cropped_size = (subject.width + margin_x * 2, subject.height + margin_y * 2)
                with Image.new("RGBA", cropped_size) as cropped:
                    cropped.paste(subject, (margin_x, margin_y))
                    cropped.save(staged["cropped_path"])
                    with cropped.getchannel("A") as alpha:
                        alpha.save(staged["alpha_path"])
                    cropped.thumbnail((16383, 16383), Image.Resampling.LANCZOS)
                    cropped.save(staged["webp_path"], lossless=True, method=3)
                    cropped.thumbnail((320, 320), Image.Resampling.LANCZOS)
                    cropped.save(staged["thumbnail_path"], quality=88, method=3)
            copyfile(source_path, staged["original_path"])
            statistics = {
                "width": original.width,
                "height": original.height,
                "processed_width": cropped_size[0],
                "processed_height": cropped_size[1],
                "original_format": image_format,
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

    return statistics | metrics | hashes | paths
