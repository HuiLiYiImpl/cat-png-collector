import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("CAT_DATA_DIR", ROOT / "data")).resolve()
STORAGE = Path(os.getenv("CAT_STORAGE_DIR", ROOT / "storage")).resolve()
FRONTEND = ROOT / "frontend" / "dist"

MAX_BYTES = int(os.getenv("CAT_MAX_BYTES", 20 * 1024 * 1024))
MAX_PIXELS = int(os.getenv("CAT_MAX_PIXELS", 24_000_000))
INTEGRATION_TOKEN = os.getenv("CAT_INTEGRATION_TOKEN", "").strip()
PIXABAY_API_KEY = os.getenv("CAT_PIXABAY_API_KEY", "").strip()
DOWNLOAD_WORKERS = max(1, min(3, int(os.getenv("CAT_DOWNLOAD_WORKERS", 3))))


def pixabay_api_key() -> str:
    return os.getenv("CAT_PIXABAY_API_KEY", "").strip()
USER_AGENT = os.getenv("CAT_USER_AGENT", "CatPNGCollector/1.0 (local photo review; Python/httpx)")
DEFAULT_LIMIT = 300
UNKNOWN_LICENSE = "授权未明确"
LOCAL_UPLOAD_LICENSE = "本地上传授权"

KEYWORDS = [
    "Cat PNG transparent", "Cute cat transparent", "Kitten PNG", "Orange tabby cat",
    "Tuxedo cat", "Calico cat", "British Shorthair", "Golden shaded cat",
    "Silver shaded cat", "Ragdoll cat", "Maine Coon", "Persian cat", "Siamese cat",
    "Bengal cat", "Norwegian Forest cat", "Black cat", "White cat", "Odd-eyed cat",
    "Munchkin cat", "Scottish Fold", "Sitting cat", "Sleeping cat", "Standing cat",
    "Cat reaching paw", "Fluffy kitten", "猫咪透明 PNG", "橘猫", "狸花猫", "布偶猫",
    "英短", "奶牛猫", "三花猫", "猫咪伸爪",
]
