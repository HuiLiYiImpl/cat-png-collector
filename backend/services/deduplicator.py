from hashlib import file_digest
from pathlib import Path

import imagehash
from PIL import Image

from .validator import fit_size


def sha256_file(path: Path) -> str:
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def _hash_input(image: Image.Image) -> Image.Image:
    background = Image.new("RGB", (96, 96), (160, 160, 160))
    with image.resize(fit_size(image.size, 96), Image.Resampling.LANCZOS) as fitted:
        center = ((96 - fitted.width) // 2, (96 - fitted.height) // 2)
        if fitted.mode == "RGBA":
            with fitted.getchannel("A") as mask:
                background.paste(fitted, center, mask=mask)
        else:
            background.paste(fitted, center)
    return background


def perceptual_hashes(image: Image.Image, subject: Image.Image) -> dict:
    with _hash_input(image) as full, _hash_input(subject) as cropped:
        return {
            "phash": str(imagehash.phash(full)),
            "dhash": str(imagehash.dhash(full)),
            "subject_phash": str(imagehash.phash(cropped)),
        }


def _distance(left: dict, right: dict, key: str) -> int:
    if not left.get(key) or not right.get(key):
        return 65
    return (int(left[key], 16) ^ int(right[key], 16)).bit_count()


def is_similar(left: dict, right: dict) -> bool:
    if _distance(left, right, "phash") <= 6 and _distance(left, right, "dhash") <= 7:
        return True
    if _distance(left, right, "subject_phash") > 5:
        return False
    left_ratio = left["subject_width"] / max(1, left["subject_height"])
    right_ratio = right["subject_width"] / max(1, right["subject_height"])
    return min(left_ratio, right_ratio) / max(left_ratio, right_ratio) >= 0.85
