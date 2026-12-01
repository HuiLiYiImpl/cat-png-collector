import re
import secrets
from collections import Counter
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.config import INTEGRATION_TOKEN, STORAGE, UNKNOWN_LICENSE

Stars = Annotated[int, Field(strict=True, ge=1, le=5)]
Rarity = Literal["R", "SR", "SSR", "UR"]
RARITY_BY_STARS = {1: "R", 2: "R", 3: "SR", 4: "SSR", 5: "UR"}
License = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
AssetId = Annotated[str, StringConstraints(min_length=1, max_length=80)]
UNLICENSED = {"", UNKNOWN_LICENSE.upper(), "授权不明", "未授权", "无授权", "未知", "UNKNOWN",
              "MISSING", "UNVERIFIED", "RESTRICTED", "FORBIDDEN", "ALL RIGHTS RESERVED"}
MediaVariant = Literal["png", "webp", "thumbnail"]
MEDIA = {
    "png": ("cropped_path", "image/png"),
    "webp": ("webp_path", "image/webp"),
    "thumbnail": ("thumbnail_path", "image/webp"),
}
NO_STORE = "private, no-store"
bearer = HTTPBearer(auto_error=False)
random = secrets.SystemRandom()


class DrawRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slots: list[Stars | Rarity | None] = Field(min_length=1, max_length=20)
    exclude_ids: list[AssetId] = Field(default_factory=list, max_length=1000)
    licenses: list[License] = Field(default_factory=list, max_length=50)
    license_allowlist: list[License] = Field(default_factory=list, max_length=50)


class AvailabilityRequest(BaseModel):
    ids: list[AssetId] = Field(max_length=500)
    license_allowlist: list[License] = Field(default_factory=list, max_length=50)
    include_profiles: bool = False


async def require_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not (INTEGRATION_TOKEN and credentials
            and secrets.compare_digest(credentials.credentials.encode(), INTEGRATION_TOKEN.encode())):
        raise HTTPException(401, "需要有效的抽卡接口令牌。",
                            headers={"WWW-Authenticate": "Bearer", "Cache-Control": NO_STORE})


router = APIRouter(prefix="/integration/v1", tags=["抽卡素材"], dependencies=[Depends(require_token)])


def licensed_sources(asset, exact=(), allowed=()):
    sources = []
    for source in asset["sources"]:
        license_name = source["license"].strip().upper()
        if (license_name in UNLICENSED or license_name.startswith("ALL RIGHTS RESERVED")
                or (exact and source["license"] not in exact)):
            continue
        is_nc = bool(re.search(r"\bNC\b", license_name))
        if allowed and not any(
            (not is_nc or re.search(r"\bNC\b", name))
            and re.match(re.escape(name) + r"(?:$|[\s（(\-])", license_name)
            for name in allowed
        ):
            continue
        sources.append({**source, "license_status": "declared"})
    return sources


def publishable_assets(db, *, rated_only=False, ids=None, exact=(), allowlist=()):
    allowed = {name.upper() for name in allowlist}
    for item in db.selected_assets(set(), rated_only=rated_only, asset_ids=ids):
        sources = licensed_sources(item, exact, allowed)
        if sources:
            yield {**item, "sources": sources}


@router.get("/pool")
async def pool(request: Request, response: Response, licenses: Annotated[list[License] | None, Query(max_length=50)] = None):
    items = publishable_assets(request.app.state.db, exact=set(licenses or []))
    counts = Counter(item["rating"] for item in items)
    unassigned = counts.pop(0, 0)
    tier_counts = Counter()
    for stars, count in counts.items():
        tier_counts[RARITY_BY_STARS[stars]] += count
    response.headers["Cache-Control"] = NO_STORE
    return {
        "total": sum(counts.values()),
        "unassigned": unassigned,
        "stars": [{"stars": stars, "count": count} for stars, count in sorted(counts.items())],
        "rarities": [{"rarity": rarity, "count": count} for rarity, count in sorted(tier_counts.items())],
    }


def compact_stats(asset):
    return {k: v for k, v in (asset.get("card_stats") or {}).items() if v is not None}


def card_profile(asset):
    return {
        "name": asset["name"] or asset["title"] or asset["id"],
        "customName": asset["name"] or "",
        "stars": asset["rating"],
        "rarity": RARITY_BY_STARS[asset["rating"]],
        "artStyle": asset["artStyle"],
        "hasAlpha": asset["hasAlpha"],
        "breed": asset["breed"] or "",
        "cardTitle": asset.get("card_title") or "",
        "cardDesc": asset.get("card_desc") or "",
        "cardStats": compact_stats(asset),
    }


@router.post("/availability")
async def availability(request: Request, response: Response, payload: AvailabilityRequest):
    items = list(publishable_assets(request.app.state.db, rated_only=True, ids=tuple(dict.fromkeys(payload.ids)),
                                    allowlist=payload.license_allowlist))
    response.headers["Cache-Control"] = NO_STORE
    result = {"ids": [item["id"] for item in items]}
    if payload.include_profiles:
        result["profiles"] = {item["id"]: card_profile(item) for item in items}
    return result


def draw_item(asset):
    asset_id = asset["id"]
    return {
        "id": asset_id,
        "name": asset["name"] or asset["title"] or asset_id,
        "customName": asset["name"] or "",
        "stars": asset["rating"],
        "rarity": RARITY_BY_STARS[asset["rating"]],
        "artStyle": asset["artStyle"],
        "hasAlpha": asset["hasAlpha"],
        "breed": asset["breed"],
        "color": asset["color"],
        "pose": asset["pose"],
        "cardTitle": asset.get("card_title") or "",
        "cardDesc": asset.get("card_desc") or "",
        "cardStats": compact_stats(asset),
        "tags": asset["tags"],
        "width": asset.get("processed_width", asset["width"]),
        "height": asset.get("processed_height", asset["height"]),
        "images": {variant: {"path": f"assets/{asset_id}/{variant}", "mime_type": mime_type}
                   for variant, (_, mime_type) in MEDIA.items()},
        "sources": asset["sources"],
    }


@router.post("/draw")
async def draw(request: Request, response: Response, payload: DrawRequest):
    excluded = set(payload.exclude_ids)
    remaining = [item for item in publishable_assets(request.app.state.db, rated_only=True,
                 exact=set(payload.licenses), allowlist=payload.license_allowlist)
                 if item["id"] not in excluded]
    needs = Counter(payload.slots)
    shortages = []
    chosen = {}
    # Reserve exact star slots before tier aliases, then use the remaining pool for null slots.
    for slot in sorted(needs, key=lambda value: (value is None, isinstance(value, str))):
        matches = [item for item in remaining
                   if slot is None or slot in (item["rating"], RARITY_BY_STARS[item["rating"]])]
        requested = needs[slot]
        if len(matches) < requested:
            key = "rarity" if isinstance(slot, str) else "stars"
            shortages.append({key: slot, "requested": requested, "available": len(matches)})
        selected = random.sample(matches, min(requested, len(matches)))
        used = {item["id"] for item in selected}
        remaining = [item for item in remaining if item["id"] not in used]
        chosen[slot] = iter(selected)
    if shortages:
        raise HTTPException(409, {"code": "INSUFFICIENT_POOL", "shortages": shortages},
                            headers={"Cache-Control": NO_STORE})
    result = [draw_item(next(chosen[slot])) for slot in payload.slots]
    response.headers["Cache-Control"] = NO_STORE
    return {"items": result}


@router.get("/assets/{asset_id}/{variant}")
async def asset_image(request: Request, asset_id: str, variant: MediaVariant):
    item = request.app.state.db.asset(asset_id)
    if not item or item["status"] != "selected" or item["rating"] == 0 or not licensed_sources(item):
        raise HTTPException(404, "素材当前不在抽卡池。", headers={"Cache-Control": NO_STORE})
    path_field, mime_type = MEDIA[variant]
    file = STORAGE / item[path_field]
    if not file.is_file():
        raise HTTPException(404, "素材文件不存在。", headers={"Cache-Control": NO_STORE})
    return FileResponse(file, media_type=mime_type, headers={"Cache-Control": NO_STORE})
