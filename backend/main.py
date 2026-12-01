import asyncio
import logging
import mimetypes
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import PurePath
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError

from backend.config import DATA, DEFAULT_LIMIT, FRONTEND, KEYWORDS, MAX_BYTES, STORAGE
from backend.crawlers import SOURCES, Candidate
from backend.database import SORTS, VIEWS, Database, encode, random_auto_rating
from backend.integration import router as integration_router
from backend.services.exporter import export_selected
from backend.services.naming import generate_card_title, generate_cat_name
from backend.services.tasks import Collector
from backend.services.validator import InvalidImage

logger = logging.getLogger(__name__)
MEDIA_DIRS = ("originals", "processed", "thumbnails")
mimetypes.add_type("image/webp", ".webp")
ArtStyle = Literal["cutout", "full_art"]
CardStatValue = Annotated[int, Field(strict=True, ge=0, le=100)]


class CardStatsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cuteness: CardStatValue | None = None
    clinginess: CardStatValue | None = None
    appetite: CardStatValue | None = None
    chaos: CardStatValue | None = None


class AssetPatch(BaseModel):
    status: Literal["pending", "selected", "rejected"] | None = None
    favorite: bool | None = None
    rating: int | None = Field(default=None, ge=0, le=5, validation_alias=AliasChoices("rating", "stars"))
    auto_rate: bool = False
    name: str | None = Field(default=None, max_length=200)
    breed: str | None = Field(default=None, max_length=120)
    card_title: str | None = Field(default=None, max_length=60, validation_alias=AliasChoices("card_title", "cardTitle"))
    card_desc: str | None = Field(default=None, max_length=300, validation_alias=AliasChoices("card_desc", "cardDesc"))
    card_stats: CardStatsPatch | None = Field(default=None, validation_alias=AliasChoices("card_stats", "cardStats"))

    def changes(self):
        changes = self.model_dump(exclude={"auto_rate"}, exclude_unset=True, exclude_none=True)
        for key, value in changes.items():
            if isinstance(value, str):
                changes[key] = value.strip()
        if "card_title" in self.model_fields_set:
            changes["card_title"] = (self.card_title or "").strip()
        if "card_desc" in self.model_fields_set:
            changes["card_desc"] = (self.card_desc or "").strip()
        if "card_stats" in self.model_fields_set:
            changes["card_stats"] = (
                None if self.card_stats is None else self.card_stats.model_dump(exclude_unset=True)
            )
        return changes


class ImportMetadata(AssetPatch):
    artStyle: ArtStyle | None = None


class BatchPatch(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=10000)
    patch: AssetPatch = Field(default_factory=AssetPatch)


class TaskInput(BaseModel):
    sources: list[str] | None = Field(default=None, max_length=20)
    keywords: list[Annotated[str, Field(max_length=160)]] = Field(default_factory=lambda: KEYWORDS.copy(), max_length=100)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=1500)


class SourcePatch(BaseModel):
    enabled: bool


class ExportInput(BaseModel):
    licenses: list[str] = Field(default_factory=list, max_length=200)


def clean_list(values):
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


@asynccontextmanager
async def lifespan(app):
    DATA.mkdir(parents=True, exist_ok=True)
    for directory in (*MEDIA_DIRS, ".incoming", "exports"):
        (STORAGE / directory).mkdir(parents=True, exist_ok=True)
    db = Database(DATA / "cats.db")
    db.recover()
    collector = Collector(db)
    app.state.db, app.state.collector = db, collector
    worker = asyncio.create_task(collector.run())
    try:
        yield
    finally:
        collector.stop()
        try:
            await asyncio.wait_for(worker, 20)
        except asyncio.TimeoutError:
            logger.warning("Download interrupted. Collection can resume on the next start.")
        db.conn.close()


app = FastAPI(title="Cat PNG Collector", lifespan=lifespan)
app.include_router(integration_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/config")
async def config():
    return {"keywords": KEYWORDS, "limit": DEFAULT_LIMIT, "max_bytes": MAX_BYTES}


@app.get("/api/names/random")
async def random_name(request: Request, rating: Annotated[int, Query(ge=0, le=5)] = 0):
    return {
        "name": generate_cat_name(request.app.state.db.used_names()),
        "card_title": generate_card_title(rating),
    }


@app.get("/api/overview")
async def overview(request: Request):
    counts = request.app.state.db.overview()
    paths = (list(DATA.glob("cats.db*")) + list((STORAGE / "exports").glob("*.zip"))
             + list((STORAGE / ".incoming").glob("*.part")))
    for path in paths:
        try:
            counts["disk_bytes"] += path.stat().st_size
        except FileNotFoundError:
            pass
    return counts


@app.get("/api/assets")
async def assets(
    request: Request, view: str = "all", source: str = "", breed: str = "",
    q: Annotated[str, Query(max_length=300)] = "", grade: str = "", group: str = "",
    sort: str = "newest", limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    stars: Annotated[int | None, Query(ge=0, le=5)] = None,
    art_style: Annotated[ArtStyle | None, Query(alias="artStyle")] = None,
):
    if view not in VIEWS or sort not in SORTS:
        raise HTTPException(422, "未知的素材分类或排序方式。")
    return request.app.state.db.assets(view=view, source=source, breed=breed,
                                        q=q, grade=grade, group=group, sort=sort, limit=limit, offset=offset,
                                        stars=stars, art_style=art_style)


@app.patch("/api/assets/{asset_id}")
async def patch_asset(request: Request, asset_id: str, payload: AssetPatch):
    db = request.app.state.db
    if not db.patch_assets([asset_id], payload.changes(), auto_rate=payload.auto_rate):
        raise HTTPException(404, "素材不存在。")
    return db.asset(asset_id)


@app.post("/api/assets/batch")
async def patch_batch(request: Request, payload: BatchPatch):
    return {"updated": request.app.state.db.patch_assets(
        payload.ids, payload.patch.changes(), auto_rate=payload.patch.auto_rate)}


@app.post("/api/import")
async def import_assets(request: Request, files: Annotated[list[UploadFile], File()],
                        metadata: Annotated[str, Form()] = ""):
    auto_rate = False
    if metadata:
        try:
            parsed_meta = ImportMetadata.model_validate_json(metadata)
            changes = parsed_meta.changes()
            auto_rate = parsed_meta.auto_rate
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_url=False, include_context=False, include_input=False)) from exc
    else:
        changes = {}
    art_style = changes.pop("artStyle", None)
    result = {"imported": 0, "merged": 0, "errors": [], "items": []}
    for file in files:
        name = PurePath((file.filename or "未命名.png").replace("\\", "/")).name[:240]
        path = STORAGE / ".incoming" / f"import-{uuid4().hex}.part"
        try:
            with path.open("wb") as output:
                size = 0
                while chunk := await file.read(64 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise InvalidImage(f"文件大于 {MAX_BYTES // (1024 * 1024)} MB。")
                    output.write(chunk)
            candidate = Candidate(website="local", page_url="", image_url="", title=PurePath(name).stem)
            file_changes = changes.copy()
            if auto_rate and file_changes.get("status") == "selected" and not file_changes.get("rating"):
                file_changes["rating"] = random_auto_rating()
            asset_id, status = await request.app.state.collector.ingest(
                path, asdict(candidate), file_changes, art_style=art_style, local_import=True)
            result["merged" if status == "merged" else "imported"] += 1
            result["items"].append(request.app.state.db.asset(asset_id))
        except (InvalidImage, OSError) as exc:
            result["errors"].append({"name": name, "error": str(exc)})
        finally:
            path.unlink(missing_ok=True)
            await file.close()
    return result


def source_list(db):
    settings = {row["id"]: bool(row["enabled"]) for row in db.read("SELECT id,enabled FROM source_settings")}
    return [
        {"id": source.id, "name": source.name, "enabled": settings.get(source.id, source.enabled_default),
         "status_note": source.status_note, "site_url": source.site_url, "terms_url": source.terms_url,
         "concurrency": source.concurrency}
        for source in SOURCES.values()
    ]


@app.get("/api/sources")
async def sources(request: Request):
    return source_list(request.app.state.db)


@app.patch("/api/sources/{source_id}")
async def patch_source(request: Request, source_id: str, payload: SourcePatch):
    if source_id not in SOURCES:
        raise HTTPException(404, "素材来源不存在。")
    db = request.app.state.db
    db.write("INSERT INTO source_settings(id,enabled) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled",
             (source_id, payload.enabled))
    return next(item for item in source_list(db) if item["id"] == source_id)


@app.get("/api/tasks")
async def tasks(request: Request):
    return request.app.state.db.tasks()


@app.post("/api/tasks", status_code=201)
async def create_task(request: Request, payload: TaskInput):
    db = request.app.state.db
    enabled = [source["id"] for source in source_list(db) if source["enabled"]]
    requested = enabled if payload.sources is None else clean_list(payload.sources)
    if not requested or any(source not in enabled for source in requested):
        raise HTTPException(422, "请选择已启用的素材来源。")
    task_id = db.create_task(requested, clean_list(payload.keywords), payload.limit)
    request.app.state.collector.wake.set()
    return db.tasks(task_id)


def get_task(request, task_id):
    task = request.app.state.db.tasks(task_id)
    if not task:
        raise HTTPException(404, "采集任务不存在。")
    return task


@app.get("/api/tasks/{task_id}")
async def task(request: Request, task_id: str):
    return get_task(request, task_id)


@app.get("/api/tasks/{task_id}/events")
async def task_events(request: Request, task_id: str):
    get_task(request, task_id)

    async def events():
        previous = None
        while True:
            if await request.is_disconnected():
                break
            snapshot = get_task(request, task_id)
            if snapshot != previous:
                yield f"event: snapshot\ndata: {encode(snapshot)}\n\n"
                previous = snapshot
                idle = 0
            else:
                idle += 1
                if idle == 20:
                    yield ": keepalive\n\n"
                    idle = 0
            await asyncio.sleep(0.5)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/tasks/{task_id}/{action}")
async def task_action(request: Request, task_id: str, action: Literal["pause", "resume", "retry"]):
    current = get_task(request, task_id)
    db, collector = request.app.state.db, request.app.state.collector
    if action == "pause" and current["status"] in {"running", "queued"}:
        collector.pause(task_id)
    elif action == "resume" and current["status"] == "paused":
        db.set_task_status(task_id, "queued")
        collector.wake.set()
    elif action == "retry" and (current["status"] == "failed" or
                                (current["status"] == "completed" and current["retryable"])):
        db.retry_task(task_id)
        collector.wake.set()
    else:
        raise HTTPException(409, "采集任务当前不能执行此操作。")
    return db.tasks(task_id)


@app.post("/api/export")
async def export(request: Request, payload: ExportInput):
    items = request.app.state.db.selected_assets(set(payload.licenses))
    if not items:
        raise HTTPException(422, "没有符合条件的已选素材。")
    async with request.app.state.collector.processor:
        archive = await asyncio.to_thread(export_selected, items, STORAGE)
    return FileResponse(archive, filename=archive.name, media_type="application/zip")


class MediaFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 206, 304):
            # Each asset ID owns its files for the lifetime of the library.
            response.headers["Cache-Control"] = "private, max-age=604800, immutable"
        return response


for directory in MEDIA_DIRS:
    app.mount(f"/media/{directory}", MediaFiles(directory=STORAGE / directory, check_dir=False),
              name=f"media_{directory}")


@app.get("/{asset_path:path}", include_in_schema=False)
async def frontend(asset_path: str):
    if asset_path == "api" or asset_path.startswith(("api/", "media/")):
        raise HTTPException(404)
    root = FRONTEND.resolve()
    candidate = (root / asset_path).resolve()
    if candidate.is_relative_to(root) and candidate.is_file():
        return FileResponse(candidate)
    if not asset_path and (root / "index.html").is_file():
        return FileResponse(root / "index.html")
    if not asset_path:
        return HTMLResponse("<h1>Cat PNG Collector</h1><p>请先运行 start.ps1 构建 Web 界面。</p>", 503)
    raise HTTPException(404)
