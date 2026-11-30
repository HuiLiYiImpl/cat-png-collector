from collections.abc import AsyncIterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Candidate, Source, SourceUnavailable, apply_tags, keyword_score, positive_int


class PNGimg(Source):
    id = "pngimg"
    name = "PNGimg"
    site_url = "https://pngimg.com/images/animals/cat"
    terms_url = "https://pngimg.com/license"
    hosts = ("pngimg.com", "www.pngimg.com")
    status_note = "猫咪分类 · CC BY-NC 4.0，仅限非商业用途"

    async def discover(self, downloader, keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        html = await downloader.get_text(self.site_url, source=self.id, concurrency=self.concurrency)
        items = BeautifulSoup(html, "html.parser").select('li[itemprop="associatedMedia"]')
        if not items:
            raise SourceUnavailable("PNGimg 猫咪分类未找到素材条目")
        ranked = []
        for item in items:
            original = item.select_one('link[itemprop="contentUrl"][href]')
            page = item.select_one('a[itemprop="url"][href]')
            thumbnail = item.select_one('img[itemprop="thumbnail"]')
            if not original or not page or not thumbnail:
                continue
            title = thumbnail.get("alt", "")
            score = keyword_score(title, keywords)
            if score:
                candidate = apply_tags(Candidate(
                    website=self.id,
                    page_url=urljoin(self.site_url, page["href"]),
                    image_url=urljoin(self.site_url, original["href"]),
                    title=title,
                    author="PNGimg.com（来源署名）",
                    license="CC BY-NC 4.0",
                    license_url=self.terms_url,
                    tags=[title] if title else [],
                    width=positive_int(thumbnail.get("width")),
                    height=positive_int(thumbnail.get("height")),
                ))
                edge = max(candidate.width, candidate.height)
                ranked.append((edge > 1000, score, edge, candidate))
        ranked.sort(key=lambda item: item[:3], reverse=True)
        for _, _, _, candidate in ranked[:limit]:
            yield candidate
