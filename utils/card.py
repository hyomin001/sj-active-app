# -*- coding: utf-8 -*-
"""러닝 기록을 인스타 스토리 규격(1080x1920) PNG 카드로 만들어 주는 모듈.

Pillow만 사용하며, 한글 폰트는 assets/fonts/NanumGothic-*.ttf 에 포함되어 있다.
결과는 bytes(PNG)로 돌려주어 st.download_button에 바로 넣을 수 있게 한다.
"""
from __future__ import annotations

import io
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from utils import logic

_DIR = os.path.dirname(os.path.abspath(__file__))
_FONT_DIR = os.path.join(os.path.dirname(_DIR), "assets", "fonts")
_REG = os.path.join(_FONT_DIR, "NanumGothic-Regular.ttf")
_BOLD = os.path.join(_FONT_DIR, "NanumGothic-Bold.ttf")

W, H = 1080, 1920

BG_TOP = (9, 12, 15)
BG_BOTTOM = (17, 26, 30)
VOLT = (182, 255, 59)
VOLT_DIM = (92, 134, 30)
CYAN = (56, 225, 255)
TEXT = (244, 247, 240)
SUB = (150, 162, 168)
CARD = (20, 27, 31)
CARD_LINE = (42, 54, 58)


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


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
    return img.resize((w, h))


def _rounded(draw, box, radius, fill=None, outline=None, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def generate_story_card(run: dict, user: dict, level_info: dict, month_km: float = 0.0,
                        streak: int = 0) -> bytes:
    """러닝 1건을 1080x1920 스토리 카드 PNG bytes로 만든다."""
    img = _gradient(W, H, BG_TOP, BG_BOTTOM).convert("RGBA")

    # ---- 배경 장식: 큰 글로우 + 사선 스피드 라인 ----
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W - 520, -300, W + 420, 640), fill=(182, 255, 59, 38))
    gd.ellipse((-420, H - 760, 520, H + 180), fill=(56, 225, 255, 26))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    img = Image.alpha_composite(img, glow)

    deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(deco)
    for i in range(7):
        x = 700 + i * 64
        dd.line((x, 0, x - 260, 380), fill=(182, 255, 59, 26 - i * 3), width=3)
    for i in range(5):
        dd.line((0, 1520 + i * 42, W, 1400 + i * 42), fill=(255, 255, 255, 10), width=2)
    img = Image.alpha_composite(img, deco)

    draw = ImageDraw.Draw(img)

    # ---- 상단 브랜드 ----
    draw.ellipse((72, 92, 96, 116), fill=VOLT)
    _draw_tracked(draw, (114, 84), "SJ ACTIVE", _font(_BOLD, 44), TEXT, tracking=10)
    draw.text((72, 146), "삼지전자 러닝 & 운동 동호회", font=_font(_REG, 30), fill=SUB)

    # 날짜 pill
    date_txt = ".".join(str(run.get("date", "")).split("-"))
    f_date = _font(_BOLD, 32)
    dw = _text_w(draw, date_txt, f_date)
    _rounded(draw, (W - 84 - dw - 48, 84, W - 72, 148), 32, fill=(24, 32, 36), outline=CARD_LINE)
    draw.text((W - 84 - dw - 24, 98), date_txt, font=f_date, fill=TEXT)

    # ---- 히어로: 거리 (숫자는 페이스 원과 겹치지 않게 폭에 맞춰 자동 축소) ----
    draw.text((72, 300), "TODAY'S RUN", font=_font(_BOLD, 30), fill=VOLT)
    km_txt = logic.fmt_km(run.get("distance_km"))
    f_km = _fit(draw, km_txt, _BOLD, 450, 280, 110)
    draw.text((64, 700), km_txt, font=f_km, fill=TEXT, anchor="ls")
    kw = _text_w(draw, km_txt, f_km)
    draw.text((64 + kw + 16, 700), "km", font=_font(_BOLD, 74), fill=VOLT, anchor="ls")

    # 오른쪽: 페이스 강조 원
    cx, cy, r = W - 196, 520, 142
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(48, 62, 66), width=3)
    draw.arc((cx - r, cy - r, cx + r, cy + r), start=-90, end=20, fill=VOLT, width=8)
    pace_txt = logic.fmt_pace(run.get("pace_sec"))
    f_pace = _fit(draw, pace_txt, _BOLD, 205, 72)
    pw = _text_w(draw, pace_txt, f_pace)
    draw.text((cx - pw / 2, cy - 58), pace_txt, font=f_pace, fill=TEXT)
    lab = "/km PACE"
    f_lab = _font(_BOLD, 24)
    draw.text((cx - _text_w(draw, lab, f_lab) / 2, cy + 38), lab, font=f_lab, fill=SUB)

    # ---- 스탯 3칸 ----
    stats = [
        ("TIME", logic.fmt_duration(run.get("duration_sec")), "완주 시간"),
        ("COURSE", (run.get("course") or "자유 코스")[:16], "오늘의 코스"),
        ("PACE", logic.pace_grade(run.get("pace_sec")), "페이스 등급"),
    ]
    top = 830
    gap = 24
    card_w = (W - 144 - gap * 2) // 3
    for i, (label, value, sub) in enumerate(stats):
        x = 72 + i * (card_w + gap)
        _rounded(draw, (x, top, x + card_w, top + 220), 28, fill=CARD, outline=CARD_LINE)
        draw.text((x + 26, top + 26), label, font=_font(_BOLD, 24), fill=VOLT)
        f_val = _fit(draw, str(value), _BOLD, card_w - 52, 46, 24)
        draw.text((x + 26, top + 78), str(value), font=f_val, fill=TEXT)
        draw.text((x + 26, top + 160), sub, font=_font(_REG, 24), fill=SUB)

    # ---- 메모 ----
    memo = (run.get("memo") or "").strip()
    if memo:
        y = 1090
        _rounded(draw, (72, y, W - 72, y + 132), 24, fill=(16, 22, 25), outline=(36, 46, 50))
        draw.text((100, y + 26), "“" + memo[:34] + ("…" if len(memo) > 34 else "") + "”",
                  font=_font(_REG, 32), fill=(206, 214, 208))

    # ---- 러너 프로필 ----
    py = 1290
    draw.text((72, py), "RUNNER", font=_font(_BOLD, 26), fill=SUB)
    nick = user.get("nickname", "")
    f_nick = _fit(draw, nick, _BOLD, 620, 66)
    draw.text((70, py + 44), nick, font=f_nick, fill=TEXT)
    dept = user.get("department", "기타")
    grade = level_info.get("grade", {})
    f_chip = _font(_BOLD, 28)
    dept_txt = f"{dept}"
    cw = _text_w(draw, dept_txt, f_chip) + 44
    _rounded(draw, (72, py + 132, 72 + cw, py + 184), 26, fill=(30, 40, 44), outline=CARD_LINE)
    draw.text((94, py + 143), dept_txt, font=f_chip, fill=CYAN)
    gtxt = f"{grade.get('icon', '')} Lv.{level_info.get('level', 1)} {grade.get('name', '')}"
    f_g = _font(_BOLD, 28)
    gw = _text_w(draw, gtxt, f_g) + 44
    _rounded(draw, (72 + cw + 16, py + 132, 72 + cw + 16 + gw, py + 184), 26,
             fill=(34, 44, 26), outline=(72, 96, 40))
    draw.text((72 + cw + 38, py + 143), gtxt, font=f_g, fill=VOLT)

    # ---- 이번 달 누적 ----
    my = 1490
    _rounded(draw, (72, my, W - 72, my + 190), 30, fill=(18, 25, 28), outline=CARD_LINE)
    draw.text((104, my + 28), "이번 달 누적", font=_font(_REG, 30), fill=SUB)
    draw.text((104, my + 74), f"{logic.fmt_km(month_km)} km", font=_font(_BOLD, 60), fill=TEXT)
    draw.text((W - 400, my + 28), "연속 기록", font=_font(_REG, 30), fill=SUB)
    draw.text((W - 400, my + 74), f"{streak}일 🔥", font=_font(_BOLD, 60), fill=VOLT)

    # ---- 푸터 ----
    draw.line((72, 1760, W - 72, 1760), fill=(40, 52, 56), width=2)
    draw.text((72, 1784), "SUWON · OSAN  RUNNING CREW", font=_font(_BOLD, 26), fill=SUB)
    tag = "#SJActive  #삼지전자  #러닝"
    f_tag = _font(_REG, 26)
    draw.text((W - 72 - _text_w(draw, tag, f_tag), 1784), tag, font=f_tag, fill=(96, 112, 118))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


def generate_level_card(user: dict, level_info: dict, stats: dict, badge_count: int,
                        total_badges: int) -> bytes:
    """내 레벨/전적을 자랑하는 1080x1920 카드(마이페이지 공유용)."""
    img = _gradient(W, H, (10, 12, 16), (18, 26, 22)).convert("RGBA")
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-260, -300, 560, 520), fill=(182, 255, 59, 44))
    gd.ellipse((W - 560, H - 620, W + 300, H + 240), fill=(56, 225, 255, 30))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(170)))
    draw = ImageDraw.Draw(img)

    draw.ellipse((72, 92, 96, 116), fill=VOLT)
    _draw_tracked(draw, (114, 84), "SJ ACTIVE", _font(_BOLD, 44), TEXT, tracking=10)
    draw.text((72, 146), "MY RUNNING PROFILE", font=_font(_REG, 30), fill=SUB)

    grade = level_info["grade"]
    # 등급 엠블럼(이모지는 폰트에 없어 직접 그린다)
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

    # 다음 목표 밴드
    ny = 1450
    _rounded(draw, (72, ny, W - 72, ny + 178), 30, fill=(18, 25, 28), outline=CARD_LINE)
    draw.text((104, ny + 24), "NEXT LEVEL", font=_font(_BOLD, 24), fill=VOLT)
    if level_info["is_max"]:
        next_txt = "MAX LEVEL · 더 이상 오를 곳이 없어요 👑"
    else:
        next_txt = f"Lv.{level_info['level'] + 1}까지 {max(0, level_info['exp_needed'] - level_info['exp_in_level']):,} EXP"
    draw.text((104, ny + 62), next_txt, font=_font(_BOLD, 40), fill=TEXT)
    draw.text((104, ny + 120), f"총 {level_info['total_exp']:,} EXP · {level_info.get('points', 0):,} P",
              font=_font(_REG, 30), fill=SUB)
    draw.text((W - 216, ny + 120), "SJ ACTIVE", font=_font(_BOLD, 26), fill=(96, 112, 118))

    draw.line((72, 1760, W - 72, 1760), fill=(40, 52, 56), width=2)
    draw.text((72, 1784), "SUWON · OSAN  RUNNING CREW", font=_font(_BOLD, 26), fill=SUB)
    tag = "#SJActive  #Lv" + str(level_info["level"])
    f_tag = _font(_REG, 26)
    draw.text((W - 72 - _text_w(draw, tag, f_tag), 1784), tag, font=f_tag, fill=(96, 112, 118))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
