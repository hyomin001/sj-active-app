# -*- coding: utf-8 -*-
"""러닝 카드 이미지(1080x1920) 생성 모듈.

- `generate_story_card(...)` : 러닝 1건을 **나의 러닝 카드** PNG bytes로 만든다.
  페이스(분 단위)에 따라 5가지 테마(엘리트·패스트·템포·리커버리·힐링)가 자동 적용된다.
- `generate_level_card(...)` : 마이페이지 프로필 카드.

Pillow만 사용하며, 한글 폰트는 assets/fonts/ 에 포함되어 있다.
- Noto Sans KR Black/Medium (본문·숫자용, OFL) — 없으면 나눔고딕으로 자동 대체
- NanumGothic Bold/Regular (예전 카드와의 호환용)
결과는 bytes(PNG)로 돌려주어 st.download_button에 바로 넣을 수 있게 한다.
"""
from __future__ import annotations

import io
import os
import threading

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from utils import logic
from utils.constants import is_treadmill

_DIR = os.path.dirname(os.path.abspath(__file__))
_FONT_DIR = os.path.join(os.path.dirname(_DIR), "assets", "fonts")
_NOTO_BLACK = os.path.join(_FONT_DIR, "NotoSansKR-Black.ttf")
_NOTO_MEDIUM = os.path.join(_FONT_DIR, "NotoSansKR-Medium.ttf")
_NANUM_BOLD = os.path.join(_FONT_DIR, "NanumGothic-Bold.ttf")
_NANUM_REG = os.path.join(_FONT_DIR, "NanumGothic-Regular.ttf")


def _pick(*paths: str) -> str:
    for path in paths:
        if os.path.exists(path):
            return path
    return paths[-1]


_BOLD = _pick(_NOTO_BLACK, _NANUM_BOLD)
_REG = _pick(_NOTO_MEDIUM, _NANUM_REG)

W, H = 1080, 1920

# 기본(레벨 카드) 팔레트
BG_TOP = (9, 12, 15)
BG_BOTTOM = (17, 26, 30)
VOLT = (182, 255, 59)
VOLT_DIM = (92, 134, 30)
CYAN = (56, 225, 255)
TEXT = (244, 247, 240)
SUB = (150, 162, 168)
CARD = (20, 27, 31)
CARD_LINE = (42, 54, 58)


# ============================================================ 페이스 테마
#: 분 단위 페이스별 테마. `max_sec`는 그 테마에 들어가는 페이스(초/km)의 상한(미만)이다.
THEMES = {
    "elite": {
        "key": "elite", "name": "ELITE", "ko": "스피드", "range": "3분대 이하",
        "bg_top": (11, 6, 10), "bg_bottom": (30, 8, 16),
        "glow1": (255, 59, 92), "glow2": (255, 138, 61),
        "accent": (255, 74, 102), "accent2": (255, 158, 74),
        "ink": (250, 244, 242), "muted": (176, 146, 152),
        "card_top": (34, 14, 22), "card_bottom": (16, 8, 13),
        "border": (108, 32, 50), "chip": (48, 16, 26), "graphic": "lightning",
    },
    "fast": {
        "key": "fast", "name": "FAST", "ko": "패스트", "range": "4분대",
        "bg_top": (6, 12, 28), "bg_bottom": (8, 24, 52),
        "glow1": (47, 123, 255), "glow2": (56, 225, 255),
        "accent": (84, 156, 255), "accent2": (88, 232, 255),
        "ink": (242, 247, 255), "muted": (142, 164, 196),
        "card_top": (14, 30, 60), "card_bottom": (7, 16, 34),
        "border": (38, 78, 140), "chip": (18, 38, 74), "graphic": "speed",
    },
    "tempo": {
        "key": "tempo", "name": "TEMPO", "ko": "데일리", "range": "5분대",
        "bg_top": (24, 10, 30), "bg_bottom": (46, 14, 26),
        "glow1": (255, 107, 107), "glow2": (255, 169, 77),
        "accent": (255, 122, 112), "accent2": (255, 186, 106),
        "ink": (255, 246, 244), "muted": (198, 158, 164),
        "card_top": (44, 20, 40), "card_bottom": (24, 10, 22),
        "border": (128, 54, 70), "chip": (56, 22, 38), "graphic": "track",
    },
    "recovery": {
        "key": "recovery", "name": "RECOVERY", "ko": "회복", "range": "6분대",
        "bg_top": (5, 20, 15), "bg_bottom": (8, 42, 33),
        "glow1": (78, 242, 168), "glow2": (31, 191, 122),
        "accent": (86, 240, 170), "accent2": (140, 255, 206),
        "ink": (240, 255, 248), "muted": (140, 184, 164),
        "card_top": (12, 42, 34), "card_bottom": (6, 22, 18),
        "border": (34, 106, 82), "chip": (16, 52, 42), "graphic": "wave",
    },
    "healing": {
        "key": "healing", "name": "HEALING", "ko": "완주", "range": "7분대 이상",
        "bg_top": (12, 14, 38), "bg_bottom": (26, 32, 66),
        "glow1": (255, 201, 58), "glow2": (127, 200, 255),
        "accent": (255, 206, 84), "accent2": (140, 208, 255),
        "ink": (246, 247, 255), "muted": (160, 170, 200),
        "card_top": (26, 32, 66), "card_bottom": (12, 15, 38),
        "border": (70, 80, 134), "chip": (26, 32, 66), "graphic": "mountain",
    },
}

_THEME_ORDER = ("elite", "fast", "tempo", "recovery", "healing")
_THEME_MAX_SEC = {"elite": 240, "fast": 300, "tempo": 360, "recovery": 420}


def pace_theme(pace_sec) -> dict:
    """페이스(초/km)로 카드 테마를 고른다.

    < 4'00" 엘리트 · 4분대 패스트 · 5분대 템포 · 6분대 리커버리 · 7분대 이상(또는 기록 없음) 힐링.
    """
    p = logic.to_float(pace_sec)
    if not p or p <= 0:
        return THEMES["healing"]
    for key in _THEME_ORDER:
        limit = _THEME_MAX_SEC.get(key)
        if limit is not None and p < limit:
            return THEMES[key]
    return THEMES["healing"]


def estimate_calories(distance_km, weight_kg: float = 65.0) -> int:
    """러닝 거리로 소모 칼로리를 추정한다(약 1.036 kcal × kg × km).

    회원 체중을 저장하지 않으므로 동호회 기본값 65kg으로 계산한 '추정치'다.
    """
    km = max(0.0, logic.to_float(distance_km, 0.0) or 0.0)
    return int(round(km * 1.036 * max(30.0, float(weight_kg or 65.0))))


# ============================================================ 기본 헬퍼
_FONT_CACHE = threading.local()


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """한글 폰트는 용량이 커서 매번 새로 열면 느리다 → (스레드별) 크기별로 캐싱한다.

    Streamlit은 세션마다 다른 스레드에서 스크립트를 돌리므로 스레드 로컬 캐시를 쓴다.
    """
    size = int(size)
    cache = getattr(_FONT_CACHE, "fonts", None)
    if cache is None:
        cache = _FONT_CACHE.fonts = {}
    key = (path, size)
    font = cache.get(key)
    if font is None:
        try:
            font = ImageFont.truetype(path, size)
        except Exception:
            font = ImageFont.load_default()
        cache[key] = font
    return font


def _text_w(draw, text, font) -> float:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def _draw_tracked(draw, xy, text, font, fill, tracking=6):
    """자간을 준 텍스트(로고 등)."""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += _text_w(draw, ch, font) + tracking


def _fit(draw, text, font_path, max_width, start_size, min_size=24, bold=True):
    """폭에 맞는 최대 글자 크기로 줄인 폰트를 돌려준다."""
    path = _BOLD if bold else _REG
    size = start_size
    while size > min_size:
        f = _font(path, size)
        if _text_w(draw, text, f) <= max_width:
            return f
        size -= 2
    return _font(path, min_size)


def _gradient(w, h, top, bottom):
    img = Image.new("RGB", (1, h))
    px = img.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return img.resize((max(1, int(w)), max(1, int(h))))


def _rounded(draw, box, radius, fill=None, outline=None, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(c))) for c in rgb[:3])


def _glow_layer(size, blobs, blur=150):
    """(cx, cy, rx, ry, color, alpha) 목록으로 부드러운 빛 번짐 레이어를 만든다."""
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for cx, cy, rx, ry, color, alpha in blobs:
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=tuple(color) + (alpha,))
    return layer.filter(ImageFilter.GaussianBlur(blur))


def _panel(img, box, radius, top, bottom, border=None, border_w=2,
           shadow_alpha=70, shadow_offset=18, highlight=True):
    """입체감 있는 둥근 패널을 그린다(그림자 → 세로 그라데이션 → 테두리 → 상단 하이라이트)."""
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = max(2, x1 - x0), max(2, y1 - y0)

    if shadow_alpha:
        pad = 60
        sh = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.rounded_rectangle((pad, pad + shadow_offset, pad + w, pad + h + shadow_offset),
                             radius=radius, fill=(0, 0, 0, shadow_alpha))
        sh = sh.filter(ImageFilter.GaussianBlur(26))
        img.alpha_composite(sh, (x0 - pad, y0 - pad))

    grad = _gradient(w, h, top, bottom).convert("RGBA")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    img.paste(grad, (x0, y0), mask)

    draw = ImageDraw.Draw(img)
    if border:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=tuple(border) + (235,),
                               width=border_w)
    if highlight:
        draw.line((x0 + radius, y0 + 2, x1 - radius, y0 + 2),
                  fill=(255, 255, 255, 26), width=2)
        # 유리처럼 비스듬히 빛이 스치는 광택(입체감)
        gloss = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(gloss).polygon(
            [(0, 0), (w, 0), (w, int(h * 0.30)), (0, int(h * 0.62))],
            fill=(255, 255, 255, 9))
        mask2 = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask2).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
        gloss.putalpha(Image.composite(gloss.getchannel("A"), Image.new("L", (w, h), 0), mask2))
        img.alpha_composite(gloss, (x0, y0))


def _pill(img, draw, xy, text, font, fg, bg, border=None, pad_x=26, pad_y=12, radius=999):
    tw = _text_w(draw, text, font)
    x, y = xy
    box = (x, y, x + tw + pad_x * 2, y + _font_height(font) + pad_y * 2)
    _rounded(draw, box, min(radius, int((box[3] - box[1]) / 2)), fill=bg,
             outline=border, width=2)
    draw.text((x + pad_x, y + pad_y), text, font=font, fill=fg)
    return box


def _font_height(font) -> int:
    try:
        ascent, descent = font.getmetrics()
        return ascent + descent
    except Exception:
        return 40


# ============================================================ 테마별 배경 그래픽
def _graphic_lightning(layer, color, color2):
    d = ImageDraw.Draw(layer)
    # 다크 카본 사선 직조
    for i in range(-6, 22):
        x = i * 90
        d.line((x, 0, x + 620, H), fill=(255, 255, 255, 9), width=2)
    for i in range(-6, 22):
        x = i * 90
        d.line((x, H, x + 620, 0), fill=(255, 255, 255, 5), width=2)
    # 붉은 마그마 번짐(카본 직조 위에 옅게)
    d.ellipse((680, 120, 1140, 620), fill=tuple(color) + (16,))
    d.ellipse((900, 900, 1240, 1500), fill=tuple(color2) + (10,))


def _graphic_speed(layer, color, color2):
    d = ImageDraw.Draw(layer)
    for i, (y, x0, x1, alpha, wid) in enumerate([
            (250, 640, 1040, 110, 10), (340, 760, 1040, 70, 7), (430, 560, 1040, 52, 5),
            (1230, 40, 560, 80, 8), (1320, 40, 420, 46, 5), (1420, 40, 640, 32, 4)]):
        d.rounded_rectangle((x0, y, x1, y + wid), radius=wid // 2,
                            fill=tuple(color if i % 2 == 0 else color2) + (alpha,))
    # 속도 화살표(셰브론)
    for i, x in enumerate((820, 900, 980)):
        d.line((x, 520, x + 70, 590), fill=tuple(color2) + (120 - i * 25,), width=9)
        d.line((x + 70, 590, x, 660), fill=tuple(color2) + (120 - i * 25,), width=9)


def _graphic_track(layer, color, color2):
    d = ImageDraw.Draw(layer)
    # 트랙 곡선(동심 타원 아크) + 레인 라인
    for i, r in enumerate((520, 610, 700)):
        box = (820 - r, 1680 - r, 820 + r, 1680 + r)
        d.arc(box, start=186, end=350, fill=tuple(color if i % 2 == 0 else color2) + (30 - i * 7,),
              width=5)
    for i in range(6):
        x = 120 + i * 150
        d.line((x, 1560, x + 300, 1710), fill=(255, 255, 255, 12), width=3)


def _graphic_wave(layer, color, color2):
    import math
    d = ImageDraw.Draw(layer)
    for k, (amp, base, alpha, col) in enumerate([(46, 330, 80, color), (34, 430, 55, color2),
                                                 (26, 1500, 60, color2), (38, 1600, 40, color)]):
        pts = []
        for x in range(0, W + 20, 20):
            pts.append((x, base + amp * math.sin((x / 190.0) + k)))
        d.line(pts, fill=tuple(col) + (alpha,), width=6 if k % 2 == 0 else 4, joint="curve")


def _graphic_mountain(layer, color, color2):
    d = ImageDraw.Draw(layer)
    # 해/달
    d.ellipse((780, 240, 980, 440), fill=tuple(color) + (46,))
    # 산 실루엣
    d.polygon([(0, 1450), (250, 1120), (470, 1380), (700, 1040), (960, 1400), (1080, 1240),
               (1080, 1560), (0, 1560)], fill=tuple(color2) + (18,))
    d.polygon([(0, 1560), (330, 1300), (620, 1560)], fill=(255, 255, 255, 10))
    # 구름
    for cx, cy, r in ((210, 560, 70), (300, 545, 52), (400, 570, 44), (860, 800, 38)):
        d.ellipse((cx - r, cy - r // 2, cx + r, cy + r // 2), fill=(255, 255, 255, 18))


_GRAPHICS = {
    "lightning": _graphic_lightning,
    "speed": _graphic_speed,
    "track": _graphic_track,
    "wave": _graphic_wave,
    "mountain": _graphic_mountain,
}


def _hero_icon(draw, key, x, y, size, accent, accent2):
    """히어로 패널 오른쪽 위의 작은 테마 아이콘(배경 그래픽과 별개로 또렷하게 보인다)."""
    s = size
    if key == "lightning":
        pts = [(x + s * .58, y), (x + s * .08, y + s * .58), (x + s * .42, y + s * .58),
               (x + s * .28, y + s), (x + s * .92, y + s * .36), (x + s * .54, y + s * .36),
               (x + s * .72, y)]
        draw.polygon(pts, fill=tuple(accent) + (230,))
        draw.line(pts + [pts[0]], fill=tuple(accent2) + (230,), width=3, joint="curve")
    elif key == "speed":
        for i in range(3):
            yy = y + s * (.18 + i * .32)
            x0 = x + s * (.10 + i * .12)
            draw.rounded_rectangle((x0, yy, x + s, yy + s * .10), radius=int(s * .05),
                                   fill=tuple(accent if i % 2 == 0 else accent2) + (220 - i * 40,))
            draw.line((x + s * .62, yy - s * .10, x + s * .82, yy + s * .05),
                      fill=tuple(accent2) + (200,), width=4)
            draw.line((x + s * .82, yy + s * .05, x + s * .62, yy + s * .20),
                      fill=tuple(accent2) + (200,), width=4)
    elif key == "track":
        for i, r in enumerate((s * .46, s * .34, s * .22)):
            draw.arc((x + s / 2 - r, y + s / 2 - r, x + s / 2 + r, y + s / 2 + r),
                     start=200, end=340, fill=tuple(accent if i % 2 == 0 else accent2) + (230,),
                     width=max(3, int(s * .05)))
    elif key == "wave":
        import math
        for k in range(2):
            pts = []
            for i in range(0, int(s) + 1, 4):
                pts.append((x + i, y + s * (.42 + k * .26) + math.sin(i / 14.0) * s * .12))
            draw.line(pts, fill=tuple(accent if k == 0 else accent2) + (220,), width=4, joint="curve")
    else:  # mountain
        draw.ellipse((x + s * .62, y + s * .02, x + s * .92, y + s * .32), fill=tuple(accent) + (220,))
        draw.polygon([(x, y + s), (x + s * .34, y + s * .34), (x + s * .58, y + s * .72),
                      (x + s * .78, y + s * .46), (x + s, y + s)], fill=tuple(accent2) + (150,))
        draw.polygon([(x, y + s), (x + s * .26, y + s * .62), (x + s * .52, y + s)],
                     fill=tuple(accent) + (120,))


# ============================================================ 나의 러닝 카드
def generate_story_card(run: dict, user: dict, level_info: dict, month_km: float = 0.0,
                        streak: int = 0) -> bytes:
    """러닝 1건을 1080x1920 '나의 러닝 카드' PNG bytes로 만든다.

    페이스에 따라 테마(색·그래픽)가 자동으로 바뀌고, 거리·시간·페이스·칼로리·레벨을
    한 장에 담는다. (함수 이름은 기존 호출부 호환을 위해 유지)
    """
    theme = pace_theme(run.get("pace_sec"))
    ink, muted = theme["ink"], theme["muted"]
    accent, accent2 = theme["accent"], theme["accent2"]

    # ---- 배경: 테마 그라데이션 + 빛 번짐 + 그래픽 ----
    img = _gradient(W, H, theme["bg_top"], theme["bg_bottom"]).convert("RGBA")
    img = Image.alpha_composite(img, _glow_layer((W, H), [
        (W - 120, 120, 460, 420, theme["glow1"], 60),
        (-80, H - 260, 420, 380, theme["glow2"], 40),
    ], blur=170))

    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _GRAPHICS[theme["graphic"]](deco, accent, accent2)
    img = Image.alpha_composite(img, deco)

    draw = ImageDraw.Draw(img)

    # ---- 상단 브랜드 / 날짜 ----
    draw.ellipse((72, 96, 98, 122), fill=accent)
    _draw_tracked(draw, (116, 86), "RUNEVERYDAY", _font(_BOLD, 44), ink, tracking=10)
    draw.text((72, 150), "누구나 함께 뛰는 오픈 러닝", font=_font(_REG, 28), fill=muted)

    date_txt = ".".join(str(run.get("date", "")).split("-"))
    f_date = _font(_BOLD, 30)
    dw = _text_w(draw, date_txt, f_date)
    _rounded(draw, (W - 84 - dw - 44, 90, W - 72, 146), 28,
             fill=tuple(theme["chip"]) + (255,), outline=tuple(theme["border"]) + (255,))
    draw.text((W - 84 - dw - 22, 102), date_txt, font=f_date, fill=ink)

    # ---- 테마 배지 ----
    f_theme = _font(_BOLD, 28)
    pace_grade = logic.pace_grade(run.get("pace_sec"))
    theme_txt = f"{theme['name']} PACE"
    detail_txt = pace_grade if pace_grade != "-" else "완주 기록"
    tw = _text_w(draw, theme_txt, f_theme)
    vw = _text_w(draw, detail_txt, _font(_BOLD, 26))
    box_w = tw + vw + 92
    _rounded(draw, (72, 208, 72 + box_w, 268), 30, fill=tuple(theme["chip"]) + (255,),
             outline=tuple(accent) + (200,), width=2)
    draw.text((100, 222), theme_txt, font=f_theme, fill=accent2)
    draw.text((100 + tw + 24, 225), detail_txt, font=_font(_BOLD, 26), fill=ink)

    # ---- 히어로 패널: 거리 + 페이스 ----
    _panel(img, (60, 300, 1020, 880), 52, theme["card_top"], theme["card_bottom"],
           border=theme["border"], shadow_alpha=120, shadow_offset=26)
    draw = ImageDraw.Draw(img)
    _rounded(draw, (96, 340, 96 + _text_w(draw, "오늘의 러닝", _font(_BOLD, 28)) + 52, 388), 24,
             fill=tuple(accent) + (44,), outline=tuple(accent) + (150,))
    draw.text((122, 349), "오늘의 러닝", font=_font(_BOLD, 28), fill=ink)

    # 히어로 왼쪽: 거리 / 오른쪽: 평균 페이스 (세로 구분선으로 영역을 나눈다)
    draw.text((98, 452), "DISTANCE · KM", font=_font(_BOLD, 24), fill=muted)
    km_txt = logic.fmt_km(run.get("distance_km"))
    f_km = _fit(draw, km_txt, _BOLD, 520, 265, 130)
    draw.text((92, 742), km_txt, font=f_km, fill=ink, anchor="ls")

    draw.line((676, 460, 676, 760), fill=tuple(theme["border"]) + (220,), width=2)
    draw.text((712, 470), "평균 페이스", font=_font(_REG, 28), fill=muted)
    pace_txt = logic.fmt_pace(run.get("pace_sec"))
    f_pace = _fit(draw, pace_txt, _BOLD, 290, 92, 48)
    draw.text((708, 690), pace_txt, font=f_pace, fill=ink, anchor="ls")
    draw.text((712, 704), "min / km", font=_font(_BOLD, 26), fill=muted)
    _hero_icon(draw, theme["graphic"], 892, 344, 72, accent, accent2)

    # 히어로 하단: 코스 (+ 실내 · 러닝머신 배지)
    draw.line((96, 790, 984, 790), fill=tuple(theme["border"]) + (200,), width=2)
    indoor = is_treadmill(run)
    course = (run.get("course") or "자유 코스").strip()
    f_course = _fit(draw, course, _BOLD, 560 if indoor else 700, 38, 24)
    draw.ellipse((98, 816, 118, 836), outline=accent, width=4)
    draw.ellipse((103, 821, 113, 831), fill=accent)
    draw.text((140, 804), course, font=f_course, fill=ink)
    if indoor:
        indoor_txt = "실내 · 러닝머신"
        f_indoor = _font(_BOLD, 24)
        iw = _text_w(draw, indoor_txt, f_indoor) + 44
        _rounded(draw, (W - 72 - iw, 800, W - 72, 848), 24, fill=tuple(accent) + (30,),
                 outline=tuple(accent) + (170,))
        draw.text((W - 72 - iw + 22, 809), indoor_txt, font=f_indoor, fill=accent2)

    # ---- 스탯 2x2 ----
    calories = estimate_calories(run.get("distance_km"))
    grade = level_info.get("grade", {}) if isinstance(level_info, dict) else {}
    tiles = [
        ("TIME", logic.fmt_duration(run.get("duration_sec")), "완주 시간"),
        ("CALORIES", f"{calories:,}", "kcal · 추정"),
        ("LEVEL", f"Lv.{level_info.get('level', 1)}", grade.get("name", "러너")),
        ("THIS MONTH", f"{logic.fmt_km(month_km)}", "km 누적"),
    ]
    gap = 24
    tw_ = (W - 120 - gap) // 2
    th_ = 176
    top = 920
    for i, (label, value, sub) in enumerate(tiles):
        x = 60 + (i % 2) * (tw_ + gap)
        y = top + (i // 2) * (th_ + gap)
        _panel(img, (x, y, x + tw_, y + th_), 34, theme["card_top"], theme["card_bottom"],
               border=theme["border"], shadow_alpha=80, shadow_offset=14, border_w=2)
        draw = ImageDraw.Draw(img)
        draw.line((x + 24, y + 2, x + 120, y + 2), fill=tuple(accent) + (170,), width=4)
        draw.text((x + 32, y + 26), label, font=_font(_BOLD, 22), fill=muted)
        f_val = _fit(draw, value, _BOLD, tw_ - 64, 58, 30)
        draw.text((x + 30, y + 62), value, font=f_val, fill=ink)
        draw.text((x + 32, y + 132), sub, font=_font(_REG, 24), fill=muted)

    # ---- 메모 ----
    memo = (run.get("memo") or "").strip()
    if memo:
        y = 1310
        _panel(img, (60, y, 1020, y + 132), 32, theme["card_top"], theme["card_bottom"],
               border=theme["border"], shadow_alpha=40, shadow_offset=10)
        draw = ImageDraw.Draw(img)
        f_memo = _fit(draw, "“" + memo + "”", _REG, 880, 32, 22, bold=False)
        draw.text((96, y + 44), "“" + memo[:40] + ("…" if len(memo) > 40 else "") + "”",
                  font=f_memo, fill=(228, 230, 238))

    # ---- 러너 스트립 ----
    sy = 1480
    _panel(img, (60, sy, 1020, sy + 200), 40, theme["card_top"], theme["card_bottom"],
           border=theme["border"], shadow_alpha=55, shadow_offset=12)
    draw = ImageDraw.Draw(img)
    # 아바타(이니셜)
    ax, ay, ar = 148, sy + 100, 54
    draw.ellipse((ax - ar, ay - ar, ax + ar, ay + ar), fill=tuple(accent) + (255,))
    initial = (user.get("nickname") or "?").strip()[:1]
    f_ini = _font(_BOLD, 48)
    draw.text((ax - _text_w(draw, initial, f_ini) / 2, ay - 30), initial, font=f_ini, fill=(12, 10, 14))
    nick = user.get("nickname", "")
    f_nick = _fit(draw, nick, _BOLD, 380, 50, 28)
    draw.text((226, sy + 42), nick, font=f_nick, fill=ink)
    draw.text((228, sy + 104), user.get("department", "기타"), font=_font(_REG, 28), fill=muted)
    # 레벨 칩
    chip_txt = f"{grade.get('name', '러너')} · Lv.{level_info.get('level', 1)}"
    f_chip = _font(_BOLD, 24)
    cw = _text_w(draw, chip_txt, f_chip) + 44
    _rounded(draw, (226, sy + 144, 226 + cw, sy + 188), 22, fill=tuple(accent) + (30,),
             outline=tuple(accent) + (170,))
    draw.text((248, sy + 153), chip_txt, font=f_chip, fill=accent2)
    # 오른쪽: 연속 기록
    draw.text((760, sy + 44), "연속 기록", font=_font(_REG, 26), fill=muted)
    draw.text((758, sy + 82), f"{streak}일", font=_font(_BOLD, 58), fill=accent2)
    draw.text((758, sy + 150), f"이번 달 {logic.fmt_km(month_km)}km", font=_font(_REG, 24), fill=muted)

    # ---- 푸터 ----
    draw.line((72, 1740, W - 72, 1740), fill=tuple(theme["border"]) + (200,), width=2)
    draw.text((72, 1766), "SUWON · OSAN  RUNNING CREW", font=_font(_BOLD, 24), fill=muted)
    tag = "#SJActive  #나의러닝카드"
    f_tag = _font(_REG, 24)
    draw.text((W - 72 - _text_w(draw, tag, f_tag), 1766), tag, font=f_tag, fill=muted)

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


# ============================================================ 프로필(레벨) 카드
def generate_level_card(user: dict, level_info: dict, stats: dict, badge_count: int,
                        total_badges: int) -> bytes:
    """내 레벨/전적을 자랑하는 1080x1920 카드(마이페이지 공유용)."""
    img = _gradient(W, H, (10, 12, 16), (18, 26, 22)).convert("RGBA")
    img = Image.alpha_composite(img, _glow_layer((W, H), [
        (140, 120, 420, 400, VOLT, 54),
        (W - 120, H - 200, 420, 400, CYAN, 38),
    ], blur=170))
    draw = ImageDraw.Draw(img)

    draw.ellipse((72, 92, 96, 116), fill=VOLT)
    _draw_tracked(draw, (114, 84), "RUNEVERYDAY", _font(_BOLD, 44), TEXT, tracking=10)
    draw.text((72, 146), "MY RUNNING PROFILE", font=_font(_REG, 30), fill=SUB)

    grade = level_info["grade"]
    ex, ey, er = 142, 322, 70
    draw.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(30, 44, 22), outline=VOLT, width=4)
    f_em = _font(_BOLD, 40)
    draw.text((ex - _text_w(draw, "SJ", f_em) / 2, ey - 24), "SJ", font=f_em, fill=VOLT)
    draw.text((250, 274), "CURRENT GRADE", font=_font(_BOLD, 24), fill=SUB)
    draw.text((250, 310), grade["name"], font=_font(_BOLD, 38), fill=TEXT)
    draw.text((72, 430), f"Lv.{level_info['level']}", font=_font(_BOLD, 170), fill=TEXT)
    f_g = _fit(draw, grade["name"], _BOLD, 900, 62)
    draw.text((74, 630), grade["name"], font=f_g, fill=VOLT)
    draw.text((74, 714), f"{user.get('nickname','')} · {user.get('department','기타')}",
              font=_font(_REG, 38), fill=SUB)

    # EXP 게이지
    bar_x, bar_y, bar_w = 72, 800, W - 144
    _rounded(draw, (bar_x, bar_y, bar_x + bar_w, bar_y + 34), 17, fill=(28, 34, 30))
    fill_w = int(bar_w * level_info["progress"])
    if fill_w > 8:
        _rounded(draw, (bar_x, bar_y, bar_x + fill_w, bar_y + 34), 17, fill=VOLT)
    draw.text((bar_x, bar_y + 54),
              f"{level_info['exp_in_level']} / {level_info['exp_needed']} EXP"
              if not level_info["is_max"] else "MAX LEVEL",
              font=_font(_REG, 30), fill=SUB)

    rows = [
        ("누적 거리", f"{logic.fmt_km(stats.get('total_km'))} km"),
        ("러닝 횟수", f"{stats.get('run_count', 0)}회"),
        ("최고 페이스", logic.fmt_pace(stats.get("best_pace_sec")) + " /km"),
        ("최장 거리", f"{logic.fmt_km(stats.get('longest_km'))} km"),
        ("획득 뱃지", f"{badge_count} / {total_badges}"),
        ("포인트", f"{level_info.get('points', 0):,} P"),
    ]
    y = 950
    for i, (label, value) in enumerate(rows):
        x = 72 if i % 2 == 0 else 570
        yy = y + (i // 2) * 150
        _rounded(draw, (x, yy, x + 438, yy + 124), 24, fill=CARD, outline=CARD_LINE)
        draw.text((x + 26, yy + 20), label, font=_font(_REG, 28), fill=SUB)
        f_v = _fit(draw, value, _BOLD, 386, 44)
        draw.text((x + 26, yy + 62), value, font=f_v, fill=TEXT)

    ny = 1450
    _rounded(draw, (72, ny, W - 72, ny + 178), 30, fill=(18, 25, 28), outline=CARD_LINE)
    draw.text((104, ny + 24), "NEXT LEVEL", font=_font(_BOLD, 24), fill=VOLT)
    if level_info["is_max"]:
        next_txt = "MAX LEVEL · 더 이상 오를 곳이 없어요"
    else:
        next_txt = f"Lv.{level_info['level'] + 1}까지 {max(0, level_info['exp_needed'] - level_info['exp_in_level']):,} EXP"
    draw.text((104, ny + 62), next_txt, font=_font(_BOLD, 40), fill=TEXT)
    draw.text((104, ny + 120), f"총 {level_info['total_exp']:,} EXP · {level_info.get('points', 0):,} P",
              font=_font(_REG, 30), fill=SUB)
    draw.text((W - 216, ny + 120), "RUNEVERYDAY", font=_font(_BOLD, 26), fill=(96, 112, 118))

    draw.line((72, 1760, W - 72, 1760), fill=(40, 52, 56), width=2)
    draw.text((72, 1784), "SUWON · OSAN  RUNNING CREW", font=_font(_BOLD, 26), fill=SUB)
    tag = "#SJActive  #Lv" + str(level_info["level"])
    f_tag = _font(_REG, 26)
    draw.text((W - 72 - _text_w(draw, tag, f_tag), 1784), tag, font=f_tag, fill=(96, 112, 118))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
