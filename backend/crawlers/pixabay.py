from collections.abc import AsyncIterator
from math import ceil

from backend.config import pixabay_api_key

from .base import Candidate, Source, SourceUnavailable, apply_tags, normalize_terms, positive_int, words

API_URL = "https://pixabay.com/api/"
LICENSE_NAME = "Pixabay License"
LICENSE_URL = "https://pixabay.com/service/license-summary/"

CAT_TERMS = {
    "cat", "cats", "kitten", "kittens", "kitty", "feline", "tabby", "calico", "tuxedo",
    "ragdoll", "persian", "siamese", "bengal", "munchkin", "sphynx", "shorthair", "longhair",
}
NOISE_TERMS = {"png", "jpg", "jpeg", "webp", "transparent", "background", "image", "picture", "photo"}
FALLBACK_QUERIES = ["cute cat", "kitten", "fluffy cat", "cat portrait"]


class _PixabayBase(Source):
    api_url = API_URL
    terms_url = LICENSE_URL
    hosts = ("pixabay.com", "cdn.pixabay.com")
    respect_robots = False
    concurrency = 2
    interval = 0.7
    art_style = "full_art"
    image_type = "photo"
    extra_params: dict[str, object] = {}
    ready_note = ""

    @property
    def enabled_default(self) -> bool:
        return bool(pixabay_api_key())

    @property
    def status_note(self) -> str:
        if pixabay_api_key():
            return self.ready_note
        return "需在服务端配置 CAT_PIXABAY_API_KEY 后启用（免费申请，100次/分钟）"

    def _build_queries(self, keywords: list[str]) -> list[str]:
        queries: list[str] = []
        for raw in keywords:
            tokens = [tok for tok in normalize_terms(raw).split() if tok not in NOISE_TERMS and tok.isascii()]
            if not tokens:
                continue
            if not any(tok in {"cat", "cats", "kitten", "kittens", "kitty"} for tok in tokens):
                tokens.append("cat")
            query = " ".join(dict.fromkeys(tokens))[:100].strip()
            if query:
                queries.append(query)
        return list(dict.fromkeys(queries)) or FALLBACK_QUERIES.copy()

    def _hit_to_candidate(self, hit: dict) -> Candidate | None:
        image_url = (hit.get("largeImageURL") or hit.get("webformatURL") or "").strip()
        if not image_url.startswith("https://"):
            return None
        raw_tags = [tag.strip() for tag in str(hit.get("tags") or "").split(",") if tag.strip()]
        tag_words = words(" ".join(raw_tags))
        if not tag_words.intersection(CAT_TERMS):
            return None
        hit_id = hit.get("id", "")
        title = ", ".join(raw_tags[:3]).title() if raw_tags else f"Pixabay Cat {hit_id}"
        return apply_tags(Candidate(
            website=self.id,
            page_url=(hit.get("pageURL") or f"https://pixabay.com/photos/id-{hit_id}/").strip(),
            image_url=image_url,
            title=title,
            author=(hit.get("user") or "Pixabay").strip(),
            license=LICENSE_NAME,
            license_url=LICENSE_URL,
            tags=raw_tags,
            width=positive_int(hit.get("imageWidth") or hit.get("webformatWidth")),
            height=positive_int(hit.get("imageHeight") or hit.get("webformatHeight")),
            art_style=self.art_style,
        ))

    async def discover(self, downloader, keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        from backend.services.downloader import DownloadError

        api_key = pixabay_api_key()
        if not api_key:
            raise SourceUnavailable("未配置 CAT_PIXABAY_API_KEY，请在服务端 .env 中填入 Pixabay API Key 后重启。")

        queries = self._build_queries(keywords)
        seen_ids: set[str] = set()
        yielded = 0
        per_page = min(100, max(25, limit))
        per_query_cap = limit if len(queries) <= 2 else max(25, ceil(limit / min(len(queries), 6)))

        for query in queries:
            if yielded >= limit:
                return
            query_yielded = 0
            page = 1
            while yielded < limit and query_yielded < per_query_cap and (page - 1) * per_page < 500:
                params = {
                    "key": api_key,
                    "q": query,
                    "image_type": self.image_type,
                    "safesearch": "true",
                    "per_page": per_page,
                    "page": page,
                    **self.extra_params,
                }
                try:
                    data = await downloader.get_json(self.api_url, source=self.id, concurrency=self.concurrency, params=params)
                except DownloadError as error:
                    if error.status_code in {400, 401, 403}:
                        raise SourceUnavailable("Pixabay API Key 无效或权限受限，请核对 CAT_PIXABAY_API_KEY。") from error
                    raise

                hits = data.get("hits") or []
                if not hits:
                    break
                for hit in hits:
                    hit_id = str(hit.get("id") or "")
                    if hit_id and hit_id in seen_ids:
                        continue
                    candidate = self._hit_to_candidate(hit)
                    if not candidate:
                        continue
                    if hit_id:
                        seen_ids.add(hit_id)
                    yield candidate
                    yielded += 1
                    query_yielded += 1
                    if yielded >= limit or query_yielded >= per_query_cap:
                        break
                total_hits = positive_int(data.get("totalHits"))
                if len(hits) < per_page or page * per_page >= min(total_hits, 500):
                    break
                page += 1


class PixabayPhoto(_PixabayBase):
    id = "pixabay"
    name = "Pixabay 猫咪写真 (JPG)"
    site_url = "https://pixabay.com/images/search/cat/"
    art_style = "full_art"
    image_type = "photo"
    extra_params = {"category": "animals", "order": "popular", "min_width": 800, "min_height": 800}
    ready_note = "官方 API · 高清猫咪满版写真（Pixabay License，可商用）"


class PixabayCutout(_PixabayBase):
    id = "pixabay_png"
    name = "Pixabay 透明抠图 (PNG)"
    site_url = "https://pixabay.com/images/search/cat/?colors=transparent"
    art_style = "cutout"
    image_type = "all"
    extra_params = {"colors": "transparent", "order": "popular", "min_width": 500, "min_height": 500}
    ready_note = "官方 API · 透明背景猫咪 PNG（Pixabay License，可商用）"
