import json
import re
from collections.abc import AsyncIterator
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import Candidate, Source, SourceUnavailable, apply_tags, keyword_score, positive_int


class PurePNG(Source):
    id = "purepng"
    name = "PurePNG"
    site_url = "https://purepng.com/tags/cat"
    terms_url = "https://purepng.com/page/terms-of-service"
    hosts = ("purepng.com", "www.purepng.com")
    status_note = "公开猫咪标签与合集 · 记录单图许可和上传者"

    async def discover(self, downloader, keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        from backend.services.downloader import DownloadError

        catalogs = [
            self.site_url,
            "https://purepng.com/tags/cats",
            "https://purepng.com/tags/cute%20cat",
            "https://purepng.com/Momo/collection/1/png-cats",
            "https://purepng.com/rolf_nalder/collection/25/cat",
        ]
        ranked = {}
        seen = set()
        for catalog in catalogs:
            if catalog in seen:
                continue
            seen.add(catalog)
            try:
                html = await downloader.get_text(catalog, source=self.id, concurrency=self.concurrency)
            except DownloadError as error:
                if error.status_code not in {404, 410}:
                    raise
                downloader.notices.append(f"PurePNG 分类页已移除：{error}")
                continue
            soup = BeautifulSoup(html, "html.parser")
            for entry in soup.select('a.card-link[href^="/photo/"]'):
                title = entry.select_one(".card-title")
                resolution = entry.select_one(".card-res")
                dimensions = re.findall(r"\d+", resolution.get_text()) if resolution else []
                edge = max(map(int, dimensions), default=0)
                url = urljoin(catalog, entry["href"])
                score = keyword_score(title.get_text(" ", strip=True) if title else "", keywords)
                ranked[url] = max(ranked.get(url, (False, 0, 0)), (edge > 1000, score, edge))
            catalog_path = urlsplit(catalog).path.split("/page/", 1)[0]
            for anchor in soup.select('a[href^="/tags/"]'):
                if anchor["href"].startswith(catalog_path + "/page/"):
                    page = urljoin(catalog, anchor["href"])
                    if page not in catalogs:
                        catalogs.append(page)
        if not ranked:
            raise SourceUnavailable("PurePNG 猫咪标签与合集未找到素材条目")

        count = 0
        for page_url, _ in sorted(ranked.items(), key=lambda item: item[1], reverse=True):
            try:
                html = await downloader.get_text(page_url, source=self.id, concurrency=self.concurrency)
            except DownloadError as error:
                if error.status_code not in {404, 410}:
                    raise
                downloader.notices.append(f"PurePNG 图片页已移除：{error}")
                continue
            soup = BeautifulSoup(html, "html.parser")
            candidate = self._parse_image(soup, page_url)
            if candidate and keyword_score(" ".join([candidate.title, *candidate.tags]), keywords):
                yield apply_tags(candidate)
                count += 1
                if count == limit:
                    return

    def _parse_image(self, soup: BeautifulSoup, page_url: str) -> Candidate | None:
        script = soup.select_one('script[type="application/ld+json"]')
        if not script:
            return None
        try:
            data = json.loads(script.get_text())
        except ValueError:
            return None
        items = data if isinstance(data, list) else [data]
        image = next((item for item in items if isinstance(item, dict) and item.get("@type") == "ImageObject"), {})
        original = soup.select_one('a[download][data-size="large"][href]')
        if not original or image.get("encodingFormat") != "image/png":
            return None
        title_element = soup.select_one("h1")
        title = title_element.get_text(" ", strip=True) if title_element else image.get("name", "")
        tags = [tag.strip() for tag in image.get("keywords", "").split(",") if tag.strip()]
        labels = {tag.casefold() for tag in tags}
        if not labels.intersection({"cat", "cats", "kitten", "kittens", "cute cat"}):
            return None

        creator = image.get("creator", {})
        page_terms = soup.get_text(" ", strip=True).casefold()
        license_text = ""
        license_url = image.get("license", self.terms_url)
        if "free for commercial use" in page_terms and "no attribution required" in page_terms:
            license_text = "PurePNG（页面标注可商用、无需署名）"
        if "creativecommons.org/publicdomain/zero/" in license_url:
            license_text = "CC0 1.0"
        return Candidate(
            website=self.id, page_url=page_url, image_url=urljoin(page_url, original["href"]),
            title=title, author=creator.get("name", "") if isinstance(creator, dict) else "",
            license=license_text, license_url=urljoin(page_url, license_url), tags=tags,
            width=positive_int(image.get("width")), height=positive_int(image.get("height")),
        )
