from collections.abc import AsyncIterator

from .base import Candidate, Source, SourceUnavailable


class FreePNGimg(Source):
    id = "freepngimg"
    name = "FreePNGimg"
    site_url = "https://freepngimg.com/animals/cats"
    terms_url = "https://freepngimg.com/tos"
    hosts = ()
    enabled_default = False
    status_note = "站点条款限制自动访问，采集任务会跳过此来源"

    async def discover(self, downloader, keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        for candidate in self._permitted_candidates():
            yield candidate

    def _permitted_candidates(self) -> tuple[Candidate, ...]:
        raise SourceUnavailable(f"{self.status_note}。{self.terms_url}")
