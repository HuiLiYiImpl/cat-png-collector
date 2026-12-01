import asyncio
import json
import logging
from dataclasses import asdict

from backend.config import DOWNLOAD_WORKERS, MAX_BYTES, MAX_PIXELS, STORAGE, USER_AGENT
from backend.crawlers import SOURCES, SourceUnavailable
from backend.services.deduplicator import sha256_file
from backend.services.downloader import DownloadError, Downloader
from backend.services.image_processor import process_image
from backend.services.validator import InvalidImage

logger = logging.getLogger(__name__)


class Collector:
    def __init__(self, db):
        self.db = db
        self.wake = asyncio.Event()
        self.processor = asyncio.Lock()
        self.active = None
        self.discovery = []
        self.stopping = False

    async def ingest(self, path, candidate, metadata=None, *, art_style=None, local_import=False):
        async with self.processor:
            sha256 = await asyncio.to_thread(sha256_file, path)
            asset_id = self.db.merge_exact(sha256, candidate, art_style=art_style, local_import=local_import)
            if asset_id:
                return asset_id, "merged"
            asset_id = self.db.next_asset_id()
            metrics = await asyncio.to_thread(process_image, path, asset_id, STORAGE, MAX_PIXELS,
                                              art_style=art_style, local_import=local_import)
            try:
                self.db.add_asset(asset_id, metrics, candidate, metadata)
            except Exception:
                for key in ("original_path", "cropped_path", "webp_path", "thumbnail_path", "alpha_path"):
                    if metrics[key]:
                        (STORAGE / metrics[key]).unlink(missing_ok=True)
                raise
            return asset_id, "accepted"

    async def run(self):
        while not self.stopping:
            self.wake.clear()
            task = self.db.read("SELECT id FROM tasks WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if task is None:
                await self.wake.wait()
                continue
            self.active = task["id"]
            try:
                await self._run_task(self.db.tasks(self.active))
            except Exception as exc:
                logger.exception("Collection task failed")
                self.db.log(self.active, f"任务失败：{exc}", "error")
                self.db.write("UPDATE task_candidates SET status='queued' WHERE task_id=? AND status='working'",
                              (self.active,))
                self.db.set_task_status(self.active, "failed")
            finally:
                self.active = None

    def pause(self, task_id):
        if self.active == task_id:
            self.db.set_task_status(task_id, "pausing")
            for discovery in self.discovery:
                discovery.cancel()
        else:
            self.db.set_task_status(task_id, "paused")
        self.db.log(task_id, "已请求暂停，正在处理的下载会先结束。" if self.active == task_id else "任务已暂停。")

    def stop(self):
        self.stopping = True
        if self.active and self.db.task_status(self.active) == "running":
            self.pause(self.active)
        self.wake.set()

    async def _run_task(self, task):
        task_id = task["id"]
        self.db.set_task_status(task_id, "running")
        self.db.log(task_id, f"采集开始，候选上限 {task['limit']} 张。")
        sources = self.db.read("SELECT source_id FROM task_sources WHERE task_id=? AND status='queued'", (task_id,))
        async with Downloader(max_bytes=MAX_BYTES, concurrency=DOWNLOAD_WORKERS, user_agent=USER_AGENT) as downloader:
            self.discovery = [
                asyncio.create_task(self._discover(task, row["source_id"], downloader))
                for row in sources
            ]
            try:
                async with asyncio.TaskGroup() as group:
                    for _ in range(DOWNLOAD_WORKERS):
                        group.create_task(self._worker(task_id, downloader, self.discovery))
                await asyncio.gather(*self.discovery, return_exceptions=True)
            finally:
                for discovery in self.discovery:
                    discovery.cancel()
                await asyncio.gather(*self.discovery, return_exceptions=True)
                self.discovery = []
        if self.db.task_status(task_id) == "pausing":
            self.db.set_task_status(task_id, "paused")
            self.db.log(task_id, "任务已暂停，可以继续采集。")
            return
        result = self.db.tasks(task_id)
        source_success = self.db.read(
            "SELECT 1 FROM task_sources WHERE task_id=? AND status='completed' LIMIT 1", (task_id,)).fetchone()
        useful = result["accepted"] + result["merged"]
        status = "completed" if useful or (source_success and not result["retryable"]) else "failed"
        self.db.set_task_status(task_id, status)
        self.db.log(task_id, f"采集结束，入库 {result['accepted']} 张，精确合并 {result['merged']} 张，"
                             f"跳过 {result['skipped']} 张，失败 {result['failed']} 张。")

    async def _discover(self, task, source_id, downloader):
        task_id = task["id"]
        adapter = SOURCES[source_id]
        found = scanned = 0
        try:
            async for candidate in adapter.discover(downloader, task["keywords"], min(task["limit"] * 3, 1500)):
                if self.db.task_status(task_id) != "running":
                    return
                scanned += 1
                found += self.db.queue_candidate(task_id, asdict(candidate), task["limit"])
                self._log_notices(task_id, downloader)
                count = self.db.read("SELECT COUNT(*) FROM task_candidates WHERE task_id=?", (task_id,)).fetchone()[0]
                if count >= task["limit"]:
                    break
        except (SourceUnavailable, DownloadError) as exc:
            self.db.log(task_id, f"{adapter.name}：{exc}", "warning")
            status = "failed" if getattr(exc, "retryable", True) else "unavailable"
        except Exception as exc:
            logger.exception("Source discovery failed for %s", source_id)
            self.db.log(task_id, f"{adapter.name}：{exc}", "error")
            status = "failed"
        else:
            status = "completed"
            self.db.log(task_id, f"{adapter.name}：检索到 {scanned} 张候选，新增 {found} 个下载地址。")
        finally:
            self._log_notices(task_id, downloader)
        self.db.write("UPDATE task_sources SET status=? WHERE task_id=? AND source_id=?",
                      (status, task_id, source_id))

    def _log_notices(self, task_id, downloader):
        notices = getattr(downloader, "notices", None)
        if notices:
            for message in notices:
                self.db.log(task_id, message, "warning")
            notices.clear()

    async def _worker(self, task_id, downloader, discovery):
        while self.db.task_status(task_id) == "running":
            row = self.db.claim_candidate(task_id, SOURCES)
            if row is not None:
                await self._download_candidate(task_id, row, downloader)
            elif all(job.done() for job in discovery):
                return
            else:
                await asyncio.sleep(0.15)

    async def _download_candidate(self, task_id, row, downloader):
        candidate = json.loads(row["metadata"])
        path = STORAGE / ".incoming" / f"{task_id}-{row['id']}.part"
        downloaded = bool(row["downloaded"])
        retryable = False
        status = "failed"
        title = candidate["title"] or candidate["image_url"]
        try:
            if not downloaded or not path.is_file():
                source = SOURCES[candidate["website"]]
                await downloader.download(candidate["image_url"], path, source=source.id,
                                          concurrency=source.concurrency)
                downloaded = True
                self.db.finish_candidate(row["id"], "working", True)
            asset_id, status = await self.ingest(path, candidate, art_style=candidate.get("art_style") or None)
            verb = "入库" if status == "accepted" else "精确重复，合并来源"
            self.db.log(task_id, f"{verb} · {asset_id} · {title}")
        except InvalidImage as exc:
            status = "skipped"
            self.db.log(task_id, f"跳过 {title}：{exc}", "warning")
        except DownloadError as exc:
            retryable = getattr(exc, "retryable", True)
            self.db.log(task_id, f"下载失败 {title}：{exc}", "error")
        except OSError as exc:
            retryable = True
            self.db.log(task_id, f"文件处理失败 {title}：{exc}", "error")
        self.db.finish_candidate(row["id"], status, downloaded, retryable)
        if not retryable:
            path.unlink(missing_ok=True)
