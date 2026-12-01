import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from protego import Protego

from backend.crawlers import SOURCES

USER_AGENT = "CatPNGCollector/1.0 (local cat asset manager)"
REDIRECTS = {301, 302, 303, 307, 308}
COOLDOWNS: dict[str, float] = {}
SECRET_QUERY_RE = re.compile(r"([?&](?:key|api_key|apikey|token|access_key)=)[^&#\s]+", re.IGNORECASE)


def redact_url(value: object) -> str:
    return SECRET_QUERY_RE.sub(r"\1***", str(value))


class DownloadError(RuntimeError):
    def __init__(self, reason: str, *, retryable: bool = False, status_code: int | None = None,
                 delay: float = 0):
        super().__init__(reason)
        self.retryable = retryable
        self.status_code = status_code
        self.delay = delay


class RobotsDenied(DownloadError):
    pass


def retry_after(value: str) -> float:
    try:
        return max(0, int(value))
    except ValueError:
        try:
            timestamp = parsedate_to_datetime(value)
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            return max(0, (timestamp - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return 0


class Downloader:
    def __init__(self, *, max_bytes: int = 20 * 1024**2, concurrency: int = 3,
                 user_agent: str = USER_AGENT, timeout: float = 25, retries: int = 3):
        self.max_bytes = max_bytes
        self.user_agent = user_agent or USER_AGENT
        self.retries = retries
        self.global_limit = asyncio.Semaphore(concurrency)
        self.site_limits: dict[str, asyncio.Semaphore] = {}
        self.robots_locks: dict[str, asyncio.Lock] = {}
        self.robots: dict[str, Protego] = {}
        self.next_request: dict[str, float] = {}
        self.notices: list[str] = []
        self.client = httpx.AsyncClient(
            headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip"},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 10)),
            limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency),
            follow_redirects=False,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.client.aclose()

    def _origin(self, url: str, source: str) -> str:
        try:
            parts = urlsplit(url)
            if (parts.scheme == "https" and parts.hostname in SOURCES[source].hosts
                    and parts.port in {None, 443} and not parts.username and not parts.password):
                return f"https://{parts.hostname}"
        except (KeyError, ValueError):
            pass
        raise DownloadError(f"拒绝访问素材来源名单之外的 HTTPS 地址：{redact_url(url)}")

    @asynccontextmanager
    async def _send(self, url: str, source: str, concurrency: int, headers: dict[str, str] | None = None):
        origin = self._origin(url, source)
        site_limit = self.site_limits.setdefault(source, asyncio.Semaphore(concurrency))
        async with site_limit:
            delay = max(self.next_request.get(origin, 0), COOLDOWNS.get(origin, 0)) - time.monotonic()
            if delay > 30:
                raise DownloadError(f"{origin} 限流，请至少 {int(delay) + 1} 秒后重试", retryable=True,
                                    status_code=429, delay=delay)
            if delay > 0:
                await asyncio.sleep(delay)

            interval = SOURCES[source].interval
            robots = self.robots.get(origin)
            if robots:
                rate = robots.request_rate(self.user_agent)
                interval = max(interval, robots.crawl_delay(self.user_agent) or 0)
                if rate and rate.requests:
                    interval = max(interval, rate.seconds / rate.requests)
            self.next_request[origin] = time.monotonic() + interval

            async with self.global_limit, asyncio.timeout(120):
                async with self.client.stream("GET", url, headers=headers) as response:
                    if response.status_code in {429, 503}:
                        wait = retry_after(response.headers.get("Retry-After", ""))
                        wait = max(wait, 2 if response.status_code == 429 else 0)
                        COOLDOWNS[origin] = max(COOLDOWNS.get(origin, 0), time.monotonic() + wait)
                    yield response

    @asynccontextmanager
    async def _request(self, url: str, source: str, concurrency: int,
                       headers: dict[str, str] | None = None, *, check_robots: bool = True):
        url = str(httpx.URL(url))
        use_robots = check_robots and getattr(SOURCES.get(source), "respect_robots", True)
        for _ in range(6):
            if use_robots:
                await self.check_allowed(url, source=source, concurrency=concurrency)
            async with self._send(url, source, concurrency, headers) as response:
                if response.status_code not in REDIRECTS:
                    yield response
                    return
                location = response.headers.get("Location")
                if not location:
                    raise DownloadError(f"HTTP {response.status_code} 缺少重定向地址：{redact_url(url)}")
                url = str(httpx.URL(urljoin(url, location)))
                # The gateway publishes a documentation redirect in place of a robots file.
                if (not use_robots and response.url.host == "api.wikimedia.org"
                        and url == "https://www.mediawiki.org/wiki/Wikimedia_APIs"):
                    yield response
                    return
        raise DownloadError(f"素材来源的重定向次数超过上限：{redact_url(url)}")

    @staticmethod
    def _expect_success(response: httpx.Response) -> None:
        code = response.status_code
        if 200 <= code < 300:
            return
        delay = retry_after(response.headers.get("Retry-After", ""))
        suffix = f"，Retry-After {int(delay) + 1} 秒" if delay else ""
        raise DownloadError(
            f"HTTP {code}{suffix}：{redact_url(response.url)}",
            retryable=code in {408, 425, 429, 500, 502, 503, 504},
            status_code=code,
            delay=delay,
        )

    async def _retry(self, operation):
        for attempt in range(self.retries + 1):
            try:
                return await operation()
            except (httpx.RequestError, TimeoutError) as error:
                if attempt == self.retries:
                    detail = redact_url(error) if str(error) else type(error).__name__
                    raise DownloadError(f"请求超时或网络中断：{detail}", retryable=True) from error
            except DownloadError as error:
                if not error.retryable or attempt == self.retries:
                    raise
                if error.delay > 30:
                    raise
            await asyncio.sleep(min(2**attempt, 8))

    @staticmethod
    async def _body(response: httpx.Response, limit: int) -> bytes:
        data = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(data) + len(chunk) > limit:
                raise DownloadError(f"网页响应超过大小上限：{redact_url(response.url)}")
            data.extend(chunk)
        return bytes(data)

    async def check_allowed(self, url: str, *, source: str, concurrency: int = 1) -> None:
        origin = self._origin(url, source)
        async with self.robots_locks.setdefault(origin, asyncio.Lock()):
            if origin not in self.robots:
                async def load():
                    async with self._request(f"{origin}/robots.txt", source, concurrency, check_robots=False) as response:
                        if response.status_code in {404, 410}:
                            return Protego.parse("")
                        if (response.url.host == "api.wikimedia.org" and response.status_code in REDIRECTS
                                and response.headers.get("Location") == "https://www.mediawiki.org/wiki/Wikimedia_APIs"):
                            return Protego.parse("")
                        self._expect_success(response)
                        rules = (await self._body(response, 512 * 1024)).decode("utf-8-sig", errors="replace")
                        if rules.lstrip().startswith("<"):
                            raise RobotsDenied(f"{origin} 未提供可读取的 robots.txt")
                        return Protego.parse(rules)

                self.robots[origin] = await load()

        if not self.robots[origin].can_fetch(url, self.user_agent):
            raise RobotsDenied(f"robots.txt 禁止自动访问：{url}")

    async def get_text(self, url: str, *, source: str, concurrency: int = 1, params=None) -> str:
        if params:
            url = str(httpx.URL(url).copy_merge_params(params))

        async def fetch():
            async with self._request(url, source, concurrency) as response:
                self._expect_success(response)
                return (await self._body(response, 4 * 1024**2)).decode("utf-8-sig", errors="replace")

        return await self._retry(fetch)

    async def get_json(self, url: str, *, source: str, concurrency: int = 1, params=None) -> dict:
        content = await self.get_text(url, source=source, concurrency=concurrency, params=params)
        try:
            result = json.loads(content)
        except ValueError as error:
            raise DownloadError(f"素材来源未返回有效 JSON：{redact_url(url)}") from error
        if not isinstance(result, dict):
            raise DownloadError(f"素材来源未返回预期的数据结构：{redact_url(url)}")
        return result

    async def download(self, url: str, part_path: Path, *, source: str, concurrency: int = 1) -> Path:
        part_path = Path(part_path)
        part_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = part_path.with_name(part_path.name + ".json")

        async def fetch():
            offset = 0
            resolved = ""
            headers = {"Accept-Encoding": "identity"}
            if part_path.exists() and checkpoint.exists():
                try:
                    saved = json.loads(checkpoint.read_text(encoding="utf-8"))
                    if saved.get("url") == url and saved.get("validator"):
                        offset = part_path.stat().st_size
                        if offset:
                            resolved = saved.get("resolved", "")
                            headers.update({"Range": f"bytes={offset}-", "If-Range": saved["validator"]})
                except (ValueError, OSError, AttributeError):
                    pass

            async with self._request(url, source, concurrency, headers) as response:
                if response.status_code == 416 and offset:
                    part_path.unlink(missing_ok=True)
                    checkpoint.unlink(missing_ok=True)
                    raise DownloadError(f"服务器已无法继续旧文件，将重新下载：{url}", retryable=True)
                self._expect_success(response)
                if response.status_code == 206 and str(response.url) != resolved:
                    part_path.unlink(missing_ok=True)
                    checkpoint.unlink(missing_ok=True)
                    raise DownloadError(f"服务器更改了原图地址，将重新下载：{url}", retryable=bool(offset))
                return await self._save(response, url, part_path, checkpoint, offset)

        try:
            return await self._retry(fetch)
        except DownloadError as error:
            if not error.retryable:
                part_path.unlink(missing_ok=True)
                checkpoint.unlink(missing_ok=True)
            raise

    async def _save(self, response: httpx.Response, url: str, path: Path, checkpoint: Path, offset: int) -> Path:
        kind = response.headers.get("Content-Type", "").casefold()
        if kind.startswith("text/") or "json" in kind or response.headers.get("Content-Encoding", "identity") != "identity":
            raise DownloadError(f"原图接口返回了网页或未知编码：{response.url}")

        expected = int(response.headers.get("Content-Length", 0))
        if response.status_code == 206:
            part = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if not offset or not part or int(part[1]) != offset or int(part[2]) + 1 != int(part[3]):
                path.unlink(missing_ok=True)
                checkpoint.unlink(missing_ok=True)
                raise DownloadError(f"服务器返回了无效的续传范围：{response.url}", retryable=bool(offset))
            expected = int(part[3])
        else:
            offset = 0
        if expected > self.max_bytes:
            raise DownloadError(f"单张图片超过 {self.max_bytes // 1024**2} MB 上限：{response.url}")

        written = offset
        started = time.monotonic()
        with path.open("ab" if offset else "wb") as output:
            if not offset:
                etag = response.headers.get("ETag", "")
                validator = etag if etag and not etag.startswith("W/") else response.headers.get("Last-Modified", "")
                checkpoint.write_text(json.dumps({"url": url, "resolved": str(response.url), "validator": validator}),
                                      encoding="utf-8")
            async for chunk in response.aiter_raw(chunk_size=65536):
                written += len(chunk)
                if written > self.max_bytes:
                    raise DownloadError(f"单张图片超过 {self.max_bytes // 1024**2} MB 上限：{response.url}")
                output.write(chunk)
                if response.url.host == "upload.wikimedia.org":
                    delay = (written - offset) / 2_900_000 - (time.monotonic() - started)
                    if delay > 0:
                        await asyncio.sleep(delay)
        if not written or (expected and written != expected):
            raise DownloadError(f"图片响应不完整：{response.url}", retryable=True)
        checkpoint.unlink(missing_ok=True)
        return path
