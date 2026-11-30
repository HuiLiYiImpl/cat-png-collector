import json
from datetime import datetime, timezone
from io import BytesIO
from math import ceil, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageFont


def _credit(source: dict) -> dict:
    license_name = source.get("license") or ""
    license_url = source.get("license_url") or ""
    known = license_name.casefold().strip() not in {"", "unknown", "unspecified", "未注明", "未知", "授权不明"}
    return {
        "website": source.get("website") or "",
        "pageUrl": source.get("page_url") or "",
        "imageUrl": source.get("image_url") or "",
        "author": source.get("author") or "",
        "license": license_name,
        "licenseUrl": license_url,
        "licenseStatus": "declared" if known else "unknown",
    }


def _contact_sheet(assets: list[dict], storage_path: Path) -> bytes:
    columns = min(len(assets), max(4, ceil(sqrt(len(assets) * 1.4))))
    rows = ceil(len(assets) / columns)
    cell_width = max(45, min(170, int(sqrt(25_000_000 / (columns * rows * 0.84)))))
    cell_height = int(cell_width * 0.84)
    font = ImageFont.load_default(size=11 if cell_width >= 70 else 8)
    with Image.new("RGB", (columns * cell_width, rows * cell_height), "#22262d") as sheet:
        draw = ImageDraw.Draw(sheet)
        for index, asset in enumerate(assets):
            left = (index % columns) * cell_width
            top = (index // columns) * cell_height
            draw.rectangle(
                (left + 3, top + 3, left + cell_width - 4, top + cell_height - 4),
                fill="#d9d7d1",
            )
            with Image.open(storage_path / asset["thumbnail_path"]) as file, file.convert("RGBA") as thumbnail:
                image_height = cell_height - 23
                thumbnail.thumbnail((cell_width - 18, image_height), Image.Resampling.LANCZOS)
                position = (left + (cell_width - thumbnail.width) // 2, top + (image_height - thumbnail.height) // 2 + 4)
                sheet.paste(thumbnail, position, thumbnail)
            draw.text(
                (left + cell_width // 2, top + cell_height - 12),
                asset["id"],
                anchor="mm",
                fill="#25282e",
                font=font,
            )
        with BytesIO() as output:
            sheet.save(output, format="JPEG", quality=87, optimize=True)
            return output.getvalue()


def export_selected(assets: list[dict], storage_path: Path) -> Path:
    if not assets:
        raise ValueError("没有符合条件的已选素材")
    directory = storage_path / "exports"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = directory / f"selected-cats-{stamp}-{uuid4().hex[:8]}.zip"
    metadata = []
    credits = []
    with TemporaryDirectory(dir=directory) as temporary:
        staged = Path(temporary) / target.name
        with ZipFile(staged, "w") as archive:
            for asset in assets:
                asset_id = asset["id"]
                png = f"png/{asset_id}.png"
                webp = f"webp/{asset_id}.webp"
                thumbnail = f"thumbnails/{asset_id}.webp"
                archive.write(storage_path / asset["cropped_path"], f"selected-cats/{png}")
                archive.write(storage_path / asset["webp_path"], f"selected-cats/{webp}")
                archive.write(storage_path / asset["thumbnail_path"], f"selected-cats/{thumbnail}")
                sources = [_credit(source) for source in (asset.get("sources") or [asset])]
                metadata.append({
                    "id": asset_id,
                    "name": asset.get("name") or "",
                    "breed": asset.get("breed") or "",
                    "color": asset.get("color") or "",
                    "pose": asset.get("pose") or "",
                    "rarity": asset.get("rarity"),
                    "image": png,
                    "webp": webp,
                    "thumbnail": thumbnail,
                    "width": asset.get("processed_width") or asset["width"],
                    "height": asset.get("processed_height") or asset["height"],
                    "rating": asset.get("rating") or 0,
                    "artStyle": asset["artStyle"],
                    "hasAlpha": asset["hasAlpha"],
                    "tags": asset.get("tags") or [],
                    "notes": asset.get("notes") or "",
                    "source": sources[0],
                })
                credits.append({"id": asset_id, "sources": sources})
            for name, content in (("cats.json", metadata), ("credits.json", credits)):
                archive.writestr(f"selected-cats/{name}", json.dumps(content, ensure_ascii=False, indent=2), ZIP_DEFLATED)
            archive.writestr("selected-cats/contact-sheet.jpg", _contact_sheet(assets, storage_path))
        staged.replace(target)
    return target
