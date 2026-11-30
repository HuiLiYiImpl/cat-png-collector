from collections.abc import AsyncIterator
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .base import Candidate, Source, SourceUnavailable, apply_tags, keyword_score, normalize_terms, positive_int, words


class WikimediaCommons(Source):
    id = "wikimedia"
    name = "Wikimedia Commons"
    site_url = "https://commons.wikimedia.org/wiki/Category:Cats_on_transparent_background"
    terms_url = "https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia"
    hosts = ("commons.wikimedia.org", "upload.wikimedia.org", "api.wikimedia.org")
    search_url = "https://api.wikimedia.org/core/v1/commons/search/page"
    status_note = "优先使用 Wikimedia 官方 API，授权以单图说明页为准"

    async def discover(self, downloader, keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        from backend.services.downloader import DownloadError

        collected = 0
        seen = set()

        async def read(pages, curated=False):
            for page_url in pages:
                if page_url in seen:
                    continue
                seen.add(page_url)
                try:
                    html = await downloader.get_text(page_url, source=self.id, concurrency=self.concurrency)
                except DownloadError as error:
                    if error.status_code in {404, 410}:
                        downloader.notices.append(str(error))
                        continue
                    raise
                candidate = self._parse_file(page_url, html)
                if candidate:
                    labels = " ".join([candidate.title, *candidate.tags])
                    cat_file = curated or words(labels).intersection({"cat", "cats", "kitten", "kittens", "feline"})
                    if cat_file and keyword_score(labels, keywords):
                        yield apply_tags(candidate)

        # The curated category and search API include overlaps, so group them by canonical file page.
        api_error = None
        try:
            api_urls = await self._search(downloader, 'incategory:"Cats on transparent background" filemime:image/png')
        except DownloadError as error:
            downloader.notices.append(f"Wikimedia API 暂不可用，继续使用公开分类页：{error}")
            api_urls = []
            api_error = error

        try:
            urls = await self._category_urls(downloader)
        except (DownloadError, SourceUnavailable) as error:
            if api_error:
                raise DownloadError(f"官方 API：{api_error}。公开分类页：{error}",
                                    retryable=api_error.retryable or error.retryable) from error
            urls = []
            downloader.notices.append(f"Wikimedia 公开分类页暂不可用：{error}")

        async for candidate in read([*urls, *api_urls], curated=True):
            yield candidate
            collected += 1
            if collected == limit:
                return

        if not api_error:
            queries = ["transparent cat", "cat no background", "transparent kitten", *keywords]
            for keyword in dict.fromkeys(queries):
                if limit <= len(seen) and len(seen) >= max(35, min(limit * 2, 220)):
                    return
                query = f"file: {normalize_terms(keyword)} transparent filemime:image/png"
                try:
                    result = await self._search(downloader, query)
                except DownloadError as error:
                    downloader.notices.append(f"Wikimedia 关键词搜索中止：{error}")
                    break
                async for candidate in read(result):
                    yield candidate
                    collected += 1
                    if collected == limit:
                        return

    async def _category_urls(self, downloader) -> list[str]:
        html = await downloader.get_text(self.site_url, source=self.id, concurrency=self.concurrency)
        entries = BeautifulSoup(html, "html.parser").select('.gallerybox a.galleryfilename[href]')
        ranked = []
        for entry in entries:
            href = entry["href"]
            if not href.casefold().endswith(".png"):
                continue
            preview = entry.find_parent(class_="gallerybox").select_one("img")
            edge = max(positive_int(preview.get(attribute)) for attribute in ("data-file-width", "data-file-height")) if preview else 0
            ranked.append((edge, urljoin(self.site_url, quote(unquote(href), safe="/:(),_-"))))
        if not ranked:
            raise SourceUnavailable("Wikimedia Commons 猫咪分类没有找到 PNG 文件")
        return [url for _, url in sorted(ranked, reverse=True)]

    async def _search(self, downloader, query: str) -> list[str]:
        data = await downloader.get_json(self.search_url, source=self.id, concurrency=self.concurrency,
                                         params={"q": query, "limit": 30})
        urls = []
        for page in data.get("pages", []):
            key = page.get("key", "")
            if key.startswith("File:") and key.casefold().endswith(".png"):
                urls.append(urljoin(self.site_url, "/wiki/" + quote(key, safe=":(),_-")))
        return urls

    def _parse_file(self, page_url: str, html: str) -> Candidate | None:
        soup = BeautifulSoup(html, "html.parser")
        link = soup.select_one(".fullMedia .internal[href], #file a[href]")
        if not link:
            return None
        original = urlsplit(urljoin(page_url, link["href"]))
        if (original.hostname != "upload.wikimedia.org" or not original.path.casefold().endswith(".png")
                or original.path.startswith("/wikipedia/commons/thumb/")):
            return None
        image_url = urlunsplit(("https", original.hostname, original.path, "", ""))
        preview = soup.select_one("#file img")
        author = soup.select_one("#fileinfotpl_aut + td")
        licenses = soup.select(".licensetpl")
        license_name = license_url = ""
        for license in licenses:
            short = license.select_one(".licensetpl_short")
            target = license.select_one(".licensetpl_link")
            if short and target:
                license_name = short.get_text(" ", strip=True)
                license_url = target.get_text(" ", strip=True)
                if license_url.startswith("http://creativecommons.org/"):
                    license_url = "https://" + license_url.removeprefix("http://")
                if license_name == "CC0":
                    license_name = "CC0 1.0"
                break
        title = soup.select_one(".mw-page-title-main")
        tags = [tag.get_text(" ", strip=True) for tag in soup.select("#mw-normal-catlinks li a")]
        return Candidate(
            website=self.id, page_url=page_url, image_url=image_url,
            title=title.get_text(" ", strip=True).removesuffix(".png") if title else "",
            author=author.get_text(" ", strip=True) if author else "", license=license_name,
            license_url=license_url, tags=tags,
            width=positive_int(preview.get("data-file-width")) if preview else 0,
            height=positive_int(preview.get("data-file-height")) if preview else 0,
        )
