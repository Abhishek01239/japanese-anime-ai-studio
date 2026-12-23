"""Turn a character's written appearance into a 2D cartoon design.

The story describes characters in words ("long dark brown hair in a low
side ponytail", "white shrine haori over a red hakama"). This module reads
those words into a design the rig can draw: colours, hair style, outfit
pieces and extras such as glasses, a scarf or fox ears. Anything it cannot
read gets a stable default picked from the character's name, so the same
character always looks the same.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

COLORS = {
    # hair / general
    "jet black": (25, 24, 30), "black": (34, 32, 40), "raven": (28, 26, 36),
    "dark brown": (70, 44, 30), "chocolate": (82, 50, 32), "chestnut": (120, 62, 36),
    "light brown": (160, 110, 70), "brown": (110, 70, 42), "auburn": (140, 56, 36),
    "ginger": (204, 102, 44), "copper": (184, 96, 50), "strawberry blonde": (226, 160, 110),
    "platinum": (232, 228, 214), "blonde": (238, 204, 110), "blond": (238, 204, 110),
    "golden": (240, 190, 70), "gold": (232, 180, 60), "honey": (220, 160, 80),
    "silver": (200, 204, 214), "white": (246, 246, 246), "grey": (150, 150, 158),
    "gray": (150, 150, 158), "ash": (170, 168, 170),
    "crimson": (176, 28, 44), "scarlet": (214, 40, 40), "red": (206, 50, 52),
    "maroon": (120, 30, 40), "burgundy": (118, 30, 52), "wine": (120, 30, 52),
    "hot pink": (236, 80, 150), "pink": (240, 150, 180), "rose": (226, 110, 140),
    "peach": (250, 190, 160), "coral": (246, 128, 110), "salmon": (244, 144, 124),
    "orange": (240, 140, 50), "amber": (230, 150, 40), "mustard": (210, 170, 50),
    "yellow": (246, 214, 70), "lemon": (250, 232, 100), "cream": (246, 236, 210),
    "beige": (226, 210, 180), "khaki": (190, 176, 130), "tan": (200, 160, 110),
    "olive": (120, 124, 60), "lime": (160, 210, 70), "mint": (160, 224, 190),
    "emerald": (30, 150, 100), "forest green": (40, 100, 60), "dark green": (40, 90, 56),
    "green": (70, 160, 90), "jade": (60, 160, 120), "teal": (30, 140, 140),
    "turquoise": (60, 200, 200), "cyan": (80, 210, 230), "aqua": (100, 220, 230),
    "sky blue": (120, 190, 240), "light blue": (140, 190, 236), "baby blue": (160, 204, 240),
    "navy": (34, 46, 90), "dark blue": (40, 56, 120), "royal blue": (50, 90, 200),
    "cobalt": (40, 80, 180), "blue": (60, 110, 200), "indigo": (70, 60, 140),
    "violet": (140, 90, 200), "purple": (120, 70, 170), "lavender": (190, 170, 230),
    "lilac": (200, 170, 220), "plum": (110, 50, 90), "magenta": (200, 50, 150),
    "hazel": (150, 110, 50), "charcoal": (60, 60, 66), "denim": (70, 100, 150),
}
SKIN = {
    "porcelain": (255, 236, 226), "pale": (252, 228, 214), "fair": (250, 222, 202),
    "light": (246, 214, 190), "peach": (248, 210, 186), "warm": (236, 190, 150),
    "olive": (214, 172, 128), "tan": (214, 164, 120), "golden": (224, 176, 124),
    "medium": (206, 152, 110), "brown": (160, 106, 70), "caramel": (186, 128, 84),
    "dark": (120, 76, 50), "deep": (98, 62, 42), "ebony": (84, 54, 38),
}
HAIR_TIES = [("twin tail", "twintails"), ("twintail", "twintails"), ("pigtail", "twintails"),
             ("side ponytail", "side_ponytail"), ("side-ponytail", "side_ponytail"),
             ("ponytail", "ponytail"), ("braid", "braid"), ("bun", "bun")]
HAIR_STYLES = [("shaved", "buzz"), ("buzz", "buzz"), ("bald", "bald"), ("afro", "afro"),
               ("spiky", "spiky"), ("messy", "messy"), ("curly", "curly"), ("wavy", "curly"),
               ("bob", "bob")]
HAIR_LENGTHS = [("very long", "long"), ("waist", "long"), ("long", "long"),
                ("shoulder", "medium"), ("medium", "medium"), ("chin", "medium"),
                ("short", "short"), ("cropped", "short")]
TOPS = ["hoodie", "jacket", "coat", "blazer", "cardigan", "sweater", "haori", "kimono",
        "yukata", "robe", "uniform", "blouse", "shirt", "t-shirt", "tee", "tank top", "vest",
        "armor", "armour", "tunic", "dress", "gown", "suit", "jumpsuit", "overalls", "top",
        "cloak", "cape", "parka"]
BOTTOMS = ["hakama", "skirt", "shorts", "jeans", "pants", "trousers", "leggings", "slacks"]
LONG_TOPS = {"coat", "robe", "kimono", "yukata", "cloak", "gown", "parka"}


@dataclass
class Design:
    name: str
    gender: str = "neutral"          # female | male | neutral (only changes small details)
    height: float = 1.0              # relative body height
    build: float = 1.0               # relative width
    skin: tuple = (248, 214, 190)
    hair: tuple = (70, 44, 30)
    hair_style: str = "straight"     # straight | spiky | messy | curly | bob | buzz | bald | afro
    hair_length: str = "short"       # short | medium | long
    hair_tie: str = "none"           # none | ponytail | twintails | side_ponytail | bun | braid
    eyes: tuple = (90, 60, 40)
    top: tuple = (60, 110, 200)
    top_kind: str = "shirt"
    sleeves: str = "long"            # long | short | none
    bottom: tuple = (40, 50, 80)
    bottom_kind: str = "pants"       # pants | shorts | skirt | long_skirt | hakama | dress
    shoes: tuple = (60, 50, 50)
    accent: tuple = (220, 60, 60)    # ribbon / tie / scarf colour
    extras: list = field(default_factory=list)   # glasses, scarf, ribbon, tie, fox_ears, ...
    tail_color: tuple | None = None


def _seed(name: str) -> int:
    return int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)


def find_color(text: str, table=COLORS, last=False):
    """The first (or last) colour named in the text; "dark brown" wins over "brown"."""
    text = text.lower()
    found = []
    taken = set()
    for key in sorted(table, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(key)}\b", text):
            span = set(range(m.start(), m.end()))
            if span & taken:
                continue
            taken |= span
            found.append((m.start(), table[key]))
    if not found:
        return None
    found.sort()
    return found[-1][1] if last else found[0][1]


def _color_before(text: str, word: str):
    """Colour named just before a garment word: 'red hakama' -> red."""
    m = re.search(rf"([a-z\s-]{{0,30}})\b{re.escape(word)}", text)
    return find_color(m.group(1), last=True) if m else None


def _shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


DEFAULT_HAIR = [(34, 32, 40), (70, 44, 30), (110, 70, 42), (238, 204, 110), (206, 50, 52),
                (60, 110, 200), (240, 150, 180), (200, 204, 214)]
DEFAULT_TOPS = [(60, 110, 200), (206, 50, 52), (70, 160, 90), (240, 140, 50), (120, 70, 170),
                (246, 236, 210), (34, 46, 90), (30, 140, 140)]


def design_from_profile(profile: dict) -> Design:
    name = profile.get("name", "?")
    app = profile.get("appearance") or {}
    seed = _seed(name)
    text = {k: str(v or "").lower() for k, v in app.items()}
    if "distinctive_features" in text:          # other spelling of special_features
        text["special_features"] = (text.get("special_features", "") + " " +
                                    text["distinctive_features"]).strip()
    gender_text = str(profile.get("gender_presentation") or profile.get("gender") or "").lower()
    gender = ("female" if re.search(r"\b(female|woman|girl|feminine)\b", gender_text) else
              "male" if re.search(r"\b(male|man|boy|masculine)\b", gender_text) else "neutral")
    d = Design(name=name, gender=gender)

    height = text.get("height", "")
    d.height = (0.86 if re.search(r"short|small|petite|tiny|child", height) else
                1.1 if re.search(r"tall|towering", height) else 1.0)
    age = profile.get("age")
    if isinstance(age, (int, float)) and age < 12:
        d.height = min(d.height, 0.8)
    build_text = " ".join([height, text.get("special_features", "")])
    d.build = (1.18 if re.search(r"broad|muscular|stocky|large|big", build_text) else
               0.92 if re.search(r"slim|slender|thin|petite|lanky", build_text) else 1.0)

    d.skin = find_color(text.get("skin_tone", ""), SKIN) or SKIN["light"]
    d.hair = find_color(text.get("hair_color", "")) or DEFAULT_HAIR[seed % len(DEFAULT_HAIR)]
    style_text = text.get("hair_style", "") + " " + text.get("hair_color", "")
    d.hair_style = next((s for k, s in HAIR_STYLES if k in style_text), "straight")
    d.hair_tie = next((s for k, s in HAIR_TIES if k in style_text), "none")
    d.hair_length = next((s for k, s in HAIR_LENGTHS if k in style_text),
                         "long" if gender == "female" else "short")
    if "fox" in text.get("hair_style", "") and "ear" in text.get("hair_style", ""):
        d.extras.append("fox_ears")
    d.eyes = find_color(text.get("eye_color", "")) or (90, 60, 40)

    cloth = text.get("clothing", "")
    tops = [t for t in TOPS if re.search(rf"\b{re.escape(t)}", cloth)]
    bottoms = [b for b in BOTTOMS if re.search(rf"\b{re.escape(b)}", cloth)]
    d.top_kind = tops[0] if tops else "shirt"
    d.top = (_color_before(cloth, tops[0]) if tops else None) or find_color(cloth) \
        or DEFAULT_TOPS[(seed >> 4) % len(DEFAULT_TOPS)]
    if bottoms:
        b = bottoms[0]
        d.bottom_kind = {"hakama": "hakama", "skirt": "skirt", "shorts": "shorts"}.get(b, "pants")
        if "long skirt" in cloth or "maxi" in cloth:
            d.bottom_kind = "long_skirt"
        d.bottom = _color_before(cloth, b) or _shade(d.top, 0.55)
    elif d.top_kind in ("dress", "gown"):
        d.bottom_kind = "dress"
        d.bottom = d.top
    elif d.top_kind in ("kimono", "yukata", "robe"):
        d.bottom_kind = "long_skirt"
        d.bottom = d.top
    else:
        d.bottom_kind = "pants"
        d.bottom = (40, 50, 80) if sum(d.top) > 300 else (50, 56, 70)
    d.sleeves = ("short" if re.search(r"t-shirt|tee|short sleeve|short-sleeve", cloth) else
                 "none" if re.search(r"tank top|sleeveless", cloth) else "long")
    if d.top_kind in LONG_TOPS:
        d.extras.append("long_top")

    acc = " ".join([cloth, text.get("accessories", ""), text.get("special_features", ""),
                    text.get("facial_features", ""), text.get("hair_style", "")])
    for word, extra in (("glasses", "glasses"), ("spectacles", "glasses"), ("scarf", "scarf"),
                        ("ribbon", "ribbon"), ("bow", "ribbon"), ("tie", "tie"),
                        ("headband", "headband"), ("cap", "cap"), ("hat", "hat"),
                        ("freckle", "freckles"), ("obi", "obi"), ("belt", "belt"),
                        ("cape", "cape"), ("cloak", "cape")):
        if re.search(rf"\b{word}", acc) and extra not in d.extras:
            d.extras.append(extra)
    for animal in ("fox", "cat", "wolf", "dog", "bunny", "rabbit"):
        if re.search(rf"\b{animal}\b[^,.]*\b(ear|ears)\b", acc + " " + text.get("hair_style", "")):
            d.extras.append(f"{'fox' if animal in ('fox', 'wolf', 'dog') else 'cat'}_ears"
                            if animal != "bunny" and animal != "rabbit" else "bunny_ears")
        if re.search(rf"\b{animal}\b[^,.]*\btail\b", acc):
            d.extras.append("tail")
    if any(e.endswith("_ears") for e in d.extras):
        d.tail_color = d.hair
    for word in ("scarf", "ribbon", "tie", "obi", "bow", "headband"):
        c = _color_before(acc, word)
        if c:
            d.accent = c
            break
    else:
        d.accent = _shade(d.top, 0.6) if sum(d.top) > 450 else (220, 60, 60)
    shoe = _color_before(acc, "shoe") or _color_before(acc, "boot") or _color_before(acc, "sneaker")
    d.shoes = shoe or ((70, 50, 40) if seed % 2 else (60, 60, 70))
    d.extras = list(dict.fromkeys(d.extras))
    return d
