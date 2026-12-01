import random
import secrets

_sys_rng = secrets.SystemRandom()

NAME_PREFIXES = (
    "奶糖", "泡芙", "布丁", "糯米", "年糕", "团子", "汤圆", "麻薯", "慕斯", "蛋挞",
    "曲奇", "华夫", "松饼", "贝果", "吐司", "焦糖", "摩卡", "拿铁", "可可", "豆浆",
    "奶茶", "椰奶", "乌龙", "抹茶", "芝士", "奶油", "酸奶", "蜜桃", "草莓", "蓝莓",
    "樱桃", "芒果", "柚子", "橘子", "荔枝", "苹果", "葡萄", "香芋", "栗子", "芝麻",
    "核桃", "花生", "红豆", "绿豆", "杏仁", "蜂蜜", "枫糖", "琥珀", "珍珠", "琉璃",
    "翡翠", "玛瑙", "珊瑚", "水晶", "星河", "银河", "极光", "星光", "月光", "晨露",
    "晚风", "云朵", "棉花", "霜降", "雪球", "冰沙", "晴空", "落日", "樱花", "桂花",
    "茉莉", "铃兰", "雏菊", "绒球", "银霜", "墨玉", "小橘", "小花", "奶牛", "三花",
    "玳瑁", "虎斑", "橘猫", "甜筒", "司康", "可颂", "奶昔", "豆花", "芋圆", "青团",
)

NAME_SUFFIXES = (
    "喵", "团", "宝", "糖", "球", "冻", "卷", "糕", "爪", "星", "影", "绒",
    "酱", "豆", "仔", "墩", "饼", "酥", "派", "露", "霜", "芽", "尾", "咪",
)

TITLES_R = (
    "午睡巡察官", "纸箱建筑师", "窗台观鸟员", "阳光收藏家", "毛线指挥官", "干饭先锋",
    "沙发守护者", "快递质检员", "肉垫按摩师", "呼噜发动机", "窗边晒背王", "踩奶小能手",
    "罐头开箱师", "猫粮品鉴官", "软萌甜心喵", "毛绒小团长", "零食雷达手", "被窝暖手宝",
)

TITLES_SR = (
    "星光漫游者", "月影占星官", "蓬松织梦师", "午夜大提琴", "幸运四叶爪", "秘境探险家",
    "极光追光喵", "暗影捕蝶手", "夜行巡逻猫", "云端打盹家", "星尘拾荒者", "草莓奶盖喵",
    "樱风拾梦猫", "流云追月使", "霓虹漫步喵", "梦境守夜猫",
)

TITLES_SSR = (
    "星河大公爵", "黄金晨曦使", "云端守望者", "圣殿祈光喵", "极昼秘境主", "繁星咏叹调",
    "玫瑰星穹使", "月华秘境王", "琥珀光影使", "银翼星辉喵",
)

TITLES_UR = (
    "万喵星海主宰", "穹顶极光圣王", "太初猫爪神谕", "星环创世帝喵", "莓果极光猫神", "星域至高猫皇",
)

TITLES_GENERAL = TITLES_R + TITLES_SR


def _all_candidates() -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for prefix in NAME_PREFIXES:
        if prefix not in seen:
            seen.add(prefix)
            names.append(prefix)
        for suffix in NAME_SUFFIXES:
            if suffix in prefix:
                continue
            full = f"{prefix}{suffix}"
            if full not in seen:
                seen.add(full)
                names.append(full)
    return names


ALL_CAT_NAMES = tuple(_all_candidates())


def generate_cat_name(used_names: set[str] | None = None, *, seed: str | None = None) -> str:
    """Return a cute Chinese cat name not currently present in `used_names`."""
    used = used_names or set()
    rng = random.Random(seed) if seed is not None else _sys_rng

    total = len(ALL_CAT_NAMES)
    for _ in range(40):
        candidate = ALL_CAT_NAMES[rng.randrange(total)]
        if candidate not in used:
            return candidate

    remaining = [name for name in ALL_CAT_NAMES if name not in used]
    if remaining:
        return rng.choice(remaining)

    base = ALL_CAT_NAMES[rng.randrange(total)]
    for num in range(2, 10000):
        numbered = f"{base}{num}"
        if numbered not in used:
            return numbered
    return base


def generate_card_title(rating: int = 0, *, seed: str | None = None) -> str:
    """Return a cute card title matched to the cat's star rating (or general pool if unrated)."""
    if rating >= 5:
        pool = TITLES_UR
    elif rating == 4:
        pool = TITLES_SSR
    elif rating == 3:
        pool = TITLES_SR
    elif rating in (1, 2):
        pool = TITLES_R
    else:
        pool = TITLES_GENERAL
    rng = random.Random(seed) if seed is not None else _sys_rng
    return pool[rng.randrange(len(pool))]
