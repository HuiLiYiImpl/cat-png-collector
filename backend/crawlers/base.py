import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.services.downloader import Downloader


@dataclass(slots=True)
class Candidate:
    website: str
    page_url: str
    image_url: str
    title: str = ""
    author: str = ""
    license: str = ""
    license_url: str = ""
    tags: list[str] = field(default_factory=list)
    breed: str = ""
    color: str = ""
    pose: str = ""
    width: int = 0
    height: int = 0


class SourceUnavailable(RuntimeError):
    retryable = False


class Source:
    id: str
    name: str
    site_url: str
    terms_url: str
    hosts: tuple[str, ...]
    enabled_default = True
    status_note = ""
    concurrency = 1
    interval = 0.5

    def discover(self, downloader: "Downloader", keywords: list[str], limit: int) -> AsyncIterator[Candidate]:
        raise NotImplementedError


ALIASES = {
    "可爱小猫": "cute kitten", "透明背景": "transparent", "猫咪": "cat", "小猫": "kitten",
    "猫": "cat", "橘色": "orange", "橘": "orange", "虎斑": "tabby", "奶牛": "tuxedo", "三花": "calico",
    "英国短毛": "british shorthair", "英短": "british shorthair", "金渐层": "golden shaded",
    "银渐层": "silver shaded", "布偶": "ragdoll", "缅因": "maine coon", "波斯": "persian",
    "暹罗": "siamese", "孟加拉": "bengal", "挪威森林": "norwegian forest", "异瞳": "odd eyed",
    "曼基康": "munchkin", "苏格兰折耳": "scottish fold", "折耳": "scottish fold", "黑": "black",
    "白": "white", "坐姿": "sitting", "站姿": "standing", "趴姿": "lying", "睡觉": "sleeping",
    "伸爪": "reaching paw", "毛茸茸": "fluffy", "可爱": "cute", "透明": "transparent",
}
BREEDS = (
    "british shorthair", "british longhair", "ragdoll", "maine coon", "persian", "siamese", "bengal",
    "norwegian forest", "munchkin", "scottish fold", "abyssinian", "oriental shorthair", "siberian",
    "turkish van", "toyger", "snowshoe", "exotic shorthair",
)
COLORS = ("golden shaded", "silver shaded", "black and white", "tortoiseshell", "calico", "tuxedo", "orange", "black", "white", "gray", "tabby")
POSES = ("reaching paw", "sitting", "standing", "sleeping", "lying", "stretching", "jumping", "walking", "running")


def normalize_terms(value: str) -> str:
    value = value.casefold()
    for label, alias in ALIASES.items():
        value = value.replace(label, f" {alias} ")
    return " ".join(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", value))


def words(value: str) -> set[str]:
    return set(normalize_terms(value).split())


def keyword_score(title: str, keywords: list[str]) -> int:
    labels = words(title)
    for common, variants in {
        "cat": {"cats", "feline", "chat"}, "kitten": {"kittens", "chaton"}, "orange": {"ginger"},
        "gray": {"grey"}, "lying": {"laying", "resting"}, "sitting": {"sit", "seated"},
        "standing": {"stand"}, "sleeping": {"sleep", "asleep"}, "stretching": {"stretch"},
    }.items():
        if labels.intersection(variants):
            labels.add(common)
    if {"black", "white"} <= labels:
        labels.add("tuxedo")
    scores = []
    for query in keywords:
        terms = words(query) - {"png", "transparent", "background", "with", "on", "a", "the", "of", "picture", "image"}
        if terms <= {"cat", "cats"}:
            scores.append(1)
        elif (terms - {"cat", "cats"}) <= labels:
            scores.append(len(terms - {"cat", "cats"}) + 1)
    return max(scores, default=1 if not keywords else 0)


def apply_tags(candidate: Candidate) -> Candidate:
    text = " " + re.sub(r"[^a-z0-9]+", " ", " ".join([candidate.title, *candidate.tags]).casefold()) + " "
    text = text.replace(" grey ", " gray ").replace(" ginger ", " orange ").replace(" laying ", " lying ")
    text = text.replace(" mainecoon ", " maine coon ").replace(" black white ", " black and white ")
    candidate.breed = next((item for item in BREEDS if f" {item} " in text), "")
    candidate.color = next((item for item in COLORS if f" {item} " in text), "")
    candidate.pose = next((item for item in POSES if f" {item} " in text), "")
    return candidate


def positive_int(value: object) -> int:
    match = re.match(r"\d+", str(value or ""))
    return int(match[0]) if match else 0
