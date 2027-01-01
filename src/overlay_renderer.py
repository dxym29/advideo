"""Render transparent 1080x1920 PNG overlays with Burmese single-line subtitles,
optional top promo banner (TikTok search-bar safe zone), intro book-cover hook card,
and bottom red watermark.

Uses Playwright (HTML/CSS via Chromium HarfBuzz shaping) as primary renderer, with
Pillow + libraqm as an optional fallback when libraqm is available. Never uses
MoviePy TextClip for Myanmar Unicode text.
"""

from __future__ import annotations

import base64
import html
import importlib.util
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features

from src.config import (
    DEFAULT_WATERMARK_TEXT,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    discover_myanmar_font,
)
from src.script_generator import Scene

# Safe vertical position below TikTok / Reels top search bar on 1080x1920
TOP_BANNER_Y = 220


@dataclass
class TimedSubtitleCue:
    """Single-line subtitle PNG overlay with start/end timestamps relative to its scene."""

    scene_number: int
    cue_index: int
    text: str
    start: float
    end: float
    overlay_path: Path


def _is_myanmar_combining(ch: str) -> bool:
    """Return True if char is a Myanmar combining mark / vowel sign / virama / tone mark."""
    cp = ord(ch)
    return (
        0x102B <= cp <= 0x103E
        or 0x1056 <= cp <= 0x1059
        or 0x105E <= cp <= 0x1060
        or 0x1062 <= cp <= 0x1064
        or 0x1067 <= cp <= 0x106D
        or 0x1071 <= cp <= 0x1074
        or 0x1082 <= cp <= 0x108D
        or cp == 0x108F
        or 0x109A <= cp <= 0x109D
    )


def _split_grapheme_clusters(text: str) -> list[str]:
    """Group Myanmar base characters together with their combining marks so splits never break syllables."""
    clusters: list[str] = []
    for ch in text:
        if clusters and (_is_myanmar_combining(ch) or clusters[-1].endswith("\u1039")):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters


def split_burmese_into_lines(text: str, max_clusters: int = 34) -> list[str]:
    """Split Burmese narration into short, readable single-line subtitle cues."""
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        return []

    # 1. First split on natural sentence / clause punctuation while keeping punctuation with its phrase
    raw_clauses = re.split(r"(?<=[။…!?၊])|\n+", cleaned)
    clauses = [c.strip() for c in raw_clauses if c and c.strip()]
    if not clauses:
        clauses = [cleaned]

    # 2. Break any overly long clause into balanced single-line chunks
    lines: list[str] = []
    for clause in clauses:
        # Handle ellipsis written as "..."
        sub_parts = re.split(r"(?<=\.\.\.)\s+", clause)
        for part in sub_parts:
            part = part.strip()
            if not part:
                continue
            clusters = _split_grapheme_clusters(part)
            if len(clusters) <= max_clusters:
                lines.append(part)
                continue

            # Prefer splitting on spaces if available
            words = part.split(" ")
            if len(words) > 1:
                current = ""
                for w in words:
                    candidate = f"{current} {w}".strip() if current else w
                    if len(_split_grapheme_clusters(candidate)) <= max_clusters:
                        current = candidate
                    else:
                        if current:
                            lines.append(current)
                        w_clusters = _split_grapheme_clusters(w)
                        if len(w_clusters) <= max_clusters:
                            current = w
                        else:
                            # Split long unspaced Burmese token at cluster boundaries
                            for i in range(0, len(w_clusters), max_clusters):
                                chunk = "".join(w_clusters[i : i + max_clusters]).strip()
                                if chunk:
                                    lines.append(chunk)
                            current = ""
                if current:
                    lines.append(current)
            else:
                # Split evenly by cluster count so lines look balanced
                n_chunks = (len(clusters) + max_clusters - 1) // max_clusters
                chunk_size = (len(clusters) + n_chunks - 1) // n_chunks
                for i in range(0, len(clusters), chunk_size):
                    chunk = "".join(clusters[i : i + chunk_size]).strip()
                    if chunk:
                        lines.append(chunk)

    return lines or [cleaned]


def compute_cue_timings(lines: list[str], total_duration: float) -> list[tuple[str, float, float]]:
    """Distribute a scene's exact audio duration across its subtitle lines proportionally."""
    if not lines:
        return []
    dur = max(0.5, float(total_duration))
    if len(lines) == 1:
        return [(lines[0], 0.0, dur)]

    weights = [max(1, len(_split_grapheme_clusters(line))) for line in lines]
    total_w = float(sum(weights))

    timings: list[tuple[str, float, float]] = []
    cursor = 0.0
    for idx, (line, w) in enumerate(zip(lines, weights)):
        if idx == len(lines) - 1:
            end = dur
        else:
            seg = dur * (w / total_w)
            end = min(dur, cursor + max(0.45, seg))
        timings.append((line, cursor, end))
        cursor = end
    return timings


def _build_font_face_css(font_path: Path | None) -> str:
    """Embed a local Myanmar TTF/OTF font as a base64 @font-face rule for offline rendering."""
    if font_path is None or not font_path.is_file():
        return ""

    font_bytes = font_path.read_bytes()
    b64 = base64.b64encode(font_bytes).decode("ascii")
    ext = font_path.suffix.lower()
    if ext == ".otf":
        mime, fmt = "font/otf", "opentype"
    elif ext == ".woff2":
        mime, fmt = "font/woff2", "woff2"
    else:
        mime, fmt = "font/ttf", "truetype"

    return f"""
    @font-face {{
      font-family: 'LocalMyanmarFont';
      src: url('data:{mime};base64,{b64}') format('{fmt}');
      font-weight: 100 900;
      font-style: normal;
      font-display: block;
    }}
    """


def _top_banner_css_and_html(top_banner_text: str) -> tuple[str, str]:
    clean_banner = top_banner_text.strip()
    banner_css = f"""
    /* Optional top promo banner (cleared below TikTok search bar) */
    .top-vignette {{
      position: absolute;
      left: 0;
      right: 0;
      top: 0;
      height: 420px;
      background: linear-gradient(
        to bottom,
        rgba(0, 0, 0, 0.56) 0%,
        rgba(0, 0, 0, 0.0) 100%
      );
    }}

    .top-banner-wrap {{
      position: absolute;
      left: 48px;
      right: 48px;
      top: {TOP_BANNER_Y}px;
      display: flex;
      justify-content: center;
      align-items: center;
    }}

    .top-banner {{
      display: inline-block;
      padding: 16px 36px 20px 36px;
      border-radius: 999px;
      background: linear-gradient(135deg, rgba(220, 38, 38, 0.94) 0%, rgba(153, 27, 27, 0.94) 100%);
      border: 3px solid rgba(255, 255, 255, 0.88);
      box-shadow: 0 12px 34px rgba(0, 0, 0, 0.58), 0 0 22px rgba(239, 68, 68, 0.45);
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: 38px;
      font-weight: 800;
      line-height: 1.45;
      color: #FFFFFF;
      text-align: center;
      text-shadow: 0 3px 10px rgba(0, 0, 0, 0.85);
    }}
    """
    banner_html = ""
    if clean_banner:
        escaped_banner = html.escape(clean_banner)
        banner_html = (
            '<div class="top-vignette"></div>'
            '<div class="top-banner-wrap">'
            f'<div class="top-banner">{escaped_banner}</div>'
            "</div>"
        )
    return banner_css, banner_html


def build_overlay_html(
    subtitle_text: str,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    font_path: Path | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> str:
    """Build a transparent 1080x1920 HTML/CSS layout with optional top banner, single-line Burmese subtitle, and red watermark."""
    escaped_sub = html.escape(subtitle_text.strip())
    escaped_wm = html.escape(watermark_text.strip())
    font_face_css = _build_font_face_css(font_path)
    banner_css, banner_html = _top_banner_css_and_html(top_banner_text)

    # Size tuned for punchy single-line readability on 9:16 mobile screens
    cluster_count = len(_split_grapheme_clusters(subtitle_text.strip()))
    if cluster_count > 36:
        font_size = 42
    elif cluster_count > 26:
        font_size = 48
    else:
        font_size = 54

    return f"""<!DOCTYPE html>
<html lang="my">
<head>
  <meta charset="UTF-8" />
  <style>
    {font_face_css}
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}
    html, body {{
      width: {width}px;
      height: {height}px;
      background: transparent !important;
      overflow: hidden;
      position: relative;
      -webkit-font-smoothing: antialiased;
    }}

    {banner_css}

    /* Subtle bottom gradient vignette so white subtitle and red watermark always pop */
    .bottom-vignette {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 680px;
      background: linear-gradient(
        to top,
        rgba(0, 0, 0, 0.84) 0%,
        rgba(0, 0, 0, 0.42) 52%,
        rgba(0, 0, 0, 0.0) 100%
      );
    }}

    /* Single-line subtitle safe zone */
    .subtitle-wrap {{
      position: absolute;
      left: 48px;
      right: 48px;
      bottom: 245px;
      display: flex;
      justify-content: center;
      align-items: center;
    }}

    .subtitle-box {{
      display: inline-block;
      max-width: 100%;
      padding: 20px 38px 24px 38px;
      border-radius: 22px;
      background: rgba(10, 12, 22, 0.78);
      border: 2px solid rgba(255, 255, 255, 0.18);
      box-shadow: 0 14px 40px rgba(0, 0, 0, 0.62);
      text-align: center;
    }}

    .subtitle-text {{
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: {font_size}px;
      font-weight: 800;
      line-height: 1.55;
      color: #FFFFFF;
      text-shadow:
        0 3px 12px rgba(0, 0, 0, 0.96),
        0 0 2px rgba(0, 0, 0, 0.95);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}

    /* Bottom red watermark */
    .watermark {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 84px;
      text-align: center;
      font-family: 'Segoe UI', 'Arial Black', 'Impact', 'LocalMyanmarFont', sans-serif;
      font-size: 42px;
      font-weight: 900;
      letter-spacing: 5px;
      text-transform: uppercase;
      color: #FF1E2D;
      -webkit-text-stroke: 2px rgba(0, 0, 0, 0.85);
      text-shadow:
        0 4px 16px rgba(0, 0, 0, 0.95),
        0 0 24px rgba(255, 30, 45, 0.45);
    }}
  </style>
</head>
<body>
  {banner_html}
  <div class="bottom-vignette"></div>
  <div class="subtitle-wrap">
    <div class="subtitle-box">
      <div class="subtitle-text">{escaped_sub}</div>
    </div>
  </div>
  <div class="watermark">{escaped_wm}</div>
</body>
</html>
"""


def build_intro_overlay_html(
    book_title: str,
    hook_title: str,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    font_path: Path | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> str:
    """Build transparent 1080x1920 overlay for the 2-second book cover intro card."""
    escaped_book = html.escape(book_title.strip())
    escaped_hook = html.escape(hook_title.strip())
    escaped_wm = html.escape(watermark_text.strip())
    font_face_css = _build_font_face_css(font_path)
    banner_css, banner_html = _top_banner_css_and_html(top_banner_text)

    hook_html = (
        f'<div class="intro-hook">{escaped_hook}</div>' if hook_title.strip() else ""
    )
    book_html = (
        f'<div class="intro-book-title">《 {escaped_book} 》</div>' if book_title.strip() else ""
    )

    return f"""<!DOCTYPE html>
<html lang="my">
<head>
  <meta charset="UTF-8" />
  <style>
    {font_face_css}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: {width}px;
      height: {height}px;
      background: transparent !important;
      overflow: hidden;
      position: relative;
      -webkit-font-smoothing: antialiased;
    }}

    {banner_css}

    .intro-bottom-fade {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 820px;
      background: linear-gradient(
        to top,
        rgba(5, 6, 12, 0.94) 0%,
        rgba(5, 6, 12, 0.72) 55%,
        rgba(5, 6, 12, 0.0) 100%
      );
    }}

    .intro-text-wrap {{
      position: absolute;
      left: 58px;
      right: 58px;
      bottom: 210px;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 20px;
      text-align: center;
    }}

    .intro-book-title {{
      display: inline-block;
      padding: 10px 28px 14px 28px;
      border-radius: 999px;
      background: rgba(15, 23, 42, 0.85);
      border: 2px solid rgba(251, 191, 36, 0.8);
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: 36px;
      font-weight: 700;
      line-height: 1.5;
      color: #FDE68A;
      text-shadow: 0 2px 10px rgba(0, 0, 0, 0.9);
    }}

    .intro-hook {{
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: 56px;
      font-weight: 900;
      line-height: 1.55;
      color: #FFFFFF;
      text-shadow:
        0 6px 22px rgba(0, 0, 0, 0.98),
        0 0 18px rgba(239, 68, 68, 0.55);
      padding: 16px 26px 20px 26px;
      border-radius: 24px;
      background: rgba(10, 12, 22, 0.72);
      border: 2px solid rgba(255, 255, 255, 0.16);
    }}

    .watermark {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 84px;
      text-align: center;
      font-family: 'Segoe UI', 'Arial Black', 'Impact', 'LocalMyanmarFont', sans-serif;
      font-size: 42px;
      font-weight: 900;
      letter-spacing: 5px;
      text-transform: uppercase;
      color: #FF1E2D;
      -webkit-text-stroke: 2px rgba(0, 0, 0, 0.85);
      text-shadow:
        0 4px 16px rgba(0, 0, 0, 0.95),
        0 0 24px rgba(255, 30, 45, 0.45);
    }}
  </style>
</head>
<body>
  {banner_html}
  <div class="intro-bottom-fade"></div>
  <div class="intro-text-wrap">
    {book_html}
    {hook_html}
  </div>
  <div class="watermark">{escaped_wm}</div>
</body>
</html>
"""


def build_intro_cover_composite(
    cover_image_path: Path,
    output_path: Path,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
) -> Path:
    """Create a 1080x1920 background image with blurred backdrop and sharp framed book cover."""
    if not cover_image_path.is_file():
        raise FileNotFoundError(f"Book cover image not found: {cover_image_path}")

    with Image.open(cover_image_path) as raw:
        raw.load()
        rgb = raw.convert("RGB")

        # Soft blurred & darkened full-frame backdrop
        bg = ImageOps.fit(rgb, (width, height), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
        darken = Image.new("RGBA", (width, height), (8, 10, 18, 130))
        bg_rgba = Image.alpha_composite(bg.convert("RGBA"), darken)

        # Sharp framed book cover positioned nicely between top banner and hook text
        max_w, max_h = 660, 920
        cover_fg = rgb.copy()
        cover_fg.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
        cw, ch = cover_fg.size
        cx = (width - cw) // 2
        cy = 345 + (max_h - ch) // 2

        # Soft drop shadow + subtle white border
        shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.rounded_rectangle(
            [(cx - 10, cy - 6), (cx + cw + 14, cy + ch + 18)],
            radius=28,
            fill=(0, 0, 0, 190),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18))
        bg_rgba = Image.alpha_composite(bg_rgba, shadow)

        border_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        bdraw = ImageDraw.Draw(border_layer)
        bdraw.rounded_rectangle(
            [(cx - 6, cy - 6), (cx + cw + 6, cy + ch + 6)],
            radius=20,
            fill=(255, 255, 255, 235),
        )
        bg_rgba = Image.alpha_composite(bg_rgba, border_layer)
        bg_rgba.paste(cover_fg, (cx, cy))

        output_path.parent.mkdir(parents=True, exist_ok=True)
        bg_rgba.convert("RGB").save(output_path, format="JPEG", quality=95)
    return output_path


def _launch_playwright_browser(playwright_instance):
    """Launch headless Chromium, automatically falling back to installed Chrome or Edge."""
    attempts = [
        ("bundled chromium", {}),
        ("system chrome", {"channel": "chrome"}),
        ("system msedge", {"channel": "msedge"}),
    ]
    errors: list[str] = []
    for label, kwargs in attempts:
        try:
            return playwright_instance.chromium.launch(headless=True, **kwargs)
        except Exception as exc:
            errors.append(f"{label}: {exc}")

    raise RuntimeError(
        "Playwright Chromium browser မဖွင့်နိုင်ပါ။ `playwright install chromium` ကို အရင် run ပေးပါ။\n"
        + "\n".join(errors)
    )


def _select_overlay_engine(engine: str) -> str:
    has_playwright = importlib.util.find_spec("playwright") is not None
    has_raqm = bool(features.check("raqm"))
    chosen = engine.lower()
    if chosen == "auto":
        if has_playwright:
            return "playwright"
        if has_raqm:
            return "pillow"
        raise RuntimeError(
            "မြန်မာစာတန်းထိုး ပုံထုတ်ရန် Playwright သို့မဟုတ် Pillow (raqm) လိုအပ်ပါသည်။\n"
            "အကြံပြုနည်း: `pip install playwright` ပြီးနောက် `playwright install chromium` run ပေးပါ။"
        )
    if chosen in ("playwright", "pillow"):
        return chosen
    raise ValueError(f"Unsupported overlay engine: {engine}. Choose 'auto', 'playwright', or 'pillow'.")


def _render_single_pillow_overlay(
    subtitle_text: str,
    out_path: Path,
    watermark_text: str,
    font_path: Path,
    width: int,
    height: int,
    top_banner_text: str = "",
) -> None:
    if not features.check("raqm"):
        raise RuntimeError(
            "Pillow တွင် libraqm မပါဝင်သောကြောင့် မြန်မာစာ ပုံပျက်နိုင်ပါသည်။ "
            "Playwright (`pip install playwright && playwright install chromium`) ကို အသုံးပြုပါ။"
        )

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    wm_font = ImageFont.truetype(str(font_path), 42, layout_engine=ImageFont.Layout.RAQM)

    clean_banner = top_banner_text.strip()
    if clean_banner:
        banner_font = ImageFont.truetype(str(font_path), 38, layout_engine=ImageFont.Layout.RAQM)
        b_bbox = draw.textbbox((0, 0), clean_banner, font=banner_font, language="my")
        b_w = b_bbox[2] - b_bbox[0]
        b_h = b_bbox[3] - b_bbox[1]
        b_pad_x, b_pad_y = 36, 20
        bx1 = (width - b_w) // 2 - b_pad_x
        bx2 = (width + b_w) // 2 + b_pad_x
        by1 = TOP_BANNER_Y
        by2 = by1 + b_h + 2 * b_pad_y
        draw.rounded_rectangle(
            [(bx1, by1), (bx2, by2)],
            radius=999,
            fill=(200, 32, 32, 238),
            outline=(255, 255, 255, 225),
            width=3,
        )
        draw.text(
            ((width - b_w) // 2, by1 + b_pad_y - b_bbox[1]),
            clean_banner,
            font=banner_font,
            fill=(255, 255, 255, 255),
            language="my",
        )

    # Single-line centered subtitle pill
    cluster_count = len(_split_grapheme_clusters(subtitle_text.strip()))
    sub_size = 42 if cluster_count > 36 else (48 if cluster_count > 26 else 54)
    sub_font = ImageFont.truetype(str(font_path), sub_size, layout_engine=ImageFont.Layout.RAQM)
    s_bbox = draw.textbbox((0, 0), subtitle_text.strip(), font=sub_font, language="my")
    s_w = s_bbox[2] - s_bbox[0]
    s_h = s_bbox[3] - s_bbox[1]
    pad_x, pad_y = 36, 22
    box_bottom = height - 245
    box_top = box_bottom - s_h - 2 * pad_y
    box_left = max(48, (width - s_w) // 2 - pad_x)
    box_right = min(width - 48, (width + s_w) // 2 + pad_x)
    draw.rounded_rectangle(
        [(box_left, box_top), (box_right, box_bottom)],
        radius=22,
        fill=(10, 12, 22, 198),
        outline=(255, 255, 255, 48),
        width=2,
    )
    draw.text(
        ((width - s_w) // 2, box_top + pad_y - s_bbox[1]),
        subtitle_text.strip(),
        font=sub_font,
        fill=(255, 255, 255, 255),
        language="my",
    )

    wm_text = watermark_text.upper()
    wm_bbox = draw.textbbox((0, 0), wm_text, font=wm_font)
    wm_w = wm_bbox[2] - wm_bbox[0]
    draw.text(
        ((width - wm_w) // 2, height - 134),
        wm_text,
        font=wm_font,
        fill=(255, 30, 45, 255),
        stroke_width=3,
        stroke_fill=(0, 0, 0, 230),
    )
    canvas.save(out_path, format="PNG")


def render_intro_cover_overlay(
    output_path: Path,
    book_title: str,
    hook_title: str,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    fonts_dir: Path | None = None,
    explicit_font: Path | None = None,
    engine: str = "auto",
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> Path:
    """Render the transparent 1080x1920 PNG overlay for the 2-second book cover intro."""
    font_path = discover_myanmar_font(fonts_dir=fonts_dir, explicit_font=explicit_font)
    chosen = _select_overlay_engine(engine)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if chosen == "playwright":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = _launch_playwright_browser(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                html_doc = build_intro_overlay_html(
                    book_title=book_title,
                    hook_title=hook_title,
                    watermark_text=watermark_text,
                    font_path=font_path,
                    width=width,
                    height=height,
                    top_banner_text=top_banner_text,
                )
                page.set_content(html_doc, wait_until="load")
                page.evaluate("() => document.fonts.ready")
                page.screenshot(path=str(output_path), omit_background=True, type="png")
            finally:
                browser.close()
        return output_path

    if font_path is None:
        raise FileNotFoundError("Myanmar font not found for Pillow intro overlay.")
    combined_text = f"{book_title} — {hook_title}".strip(" —")
    _render_single_pillow_overlay(
        subtitle_text=combined_text,
        out_path=output_path,
        watermark_text=watermark_text,
        font_path=font_path,
        width=width,
        height=height,
        top_banner_text=top_banner_text,
    )
    return output_path


def render_timed_scene_overlays(
    scenes: list[Scene],
    scene_durations: list[float],
    output_dir: Path,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    fonts_dir: Path | None = None,
    explicit_font: Path | None = None,
    engine: str = "auto",
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> dict[int, list[TimedSubtitleCue]]:
    """Render one-line-at-a-time transparent PNG subtitle cues for every scene."""
    font_path = discover_myanmar_font(fonts_dir=fonts_dir, explicit_font=explicit_font)
    if font_path:
        print(f"  Using Myanmar font: {font_path}")
    chosen = _select_overlay_engine(engine)
    output_dir.mkdir(parents=True, exist_ok=True)

    cues_by_scene: dict[int, list[TimedSubtitleCue]] = {}
    planned: list[tuple[Scene, int, str, float, float, Path]] = []

    for scene, dur in zip(scenes, scene_durations):
        lines = split_burmese_into_lines(scene.burmese_narration)
        timings = compute_cue_timings(lines, dur)
        cues_by_scene[scene.scene_number] = []
        for cue_idx, (line_text, start, end) in enumerate(timings, start=1):
            out_path = output_dir / f"scene_{scene.scene_number}_cue_{cue_idx:02d}.png"
            planned.append((scene, cue_idx, line_text, start, end, out_path))

    if chosen == "playwright":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = _launch_playwright_browser(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                for scene, cue_idx, line_text, start, end, out_path in planned:
                    html_doc = build_overlay_html(
                        subtitle_text=line_text,
                        watermark_text=watermark_text,
                        font_path=font_path,
                        width=width,
                        height=height,
                        top_banner_text=top_banner_text,
                    )
                    page.set_content(html_doc, wait_until="load")
                    page.evaluate("() => document.fonts.ready")
                    page.screenshot(path=str(out_path), omit_background=True, type="png")
                    cues_by_scene[scene.scene_number].append(
                        TimedSubtitleCue(
                            scene_number=scene.scene_number,
                            cue_index=cue_idx,
                            text=line_text,
                            start=start,
                            end=end,
                            overlay_path=out_path,
                        )
                    )
            finally:
                browser.close()
    else:
        if font_path is None:
            raise FileNotFoundError("Myanmar font not found for Pillow subtitle overlay.")
        for scene, cue_idx, line_text, start, end, out_path in planned:
            _render_single_pillow_overlay(
                subtitle_text=line_text,
                out_path=out_path,
                watermark_text=watermark_text,
                font_path=font_path,
                width=width,
                height=height,
                top_banner_text=top_banner_text,
            )
            cues_by_scene[scene.scene_number].append(
                TimedSubtitleCue(
                    scene_number=scene.scene_number,
                    cue_index=cue_idx,
                    text=line_text,
                    start=start,
                    end=end,
                    overlay_path=out_path,
                )
            )

    print(f"  Rendered {len(planned)} single-line Burmese subtitle PNG cues across {len(scenes)} scenes.")
    return cues_by_scene


def render_all_overlays(
    scenes: list[Scene],
    output_dir: Path,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    fonts_dir: Path | None = None,
    explicit_font: Path | None = None,
    engine: str = "auto",
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> list[Path]:
    """Legacy helper rendering one overlay PNG per scene (kept for CLI compatibility)."""
    font_path = discover_myanmar_font(fonts_dir=fonts_dir, explicit_font=explicit_font)
    chosen = _select_overlay_engine(engine)
    output_dir.mkdir(parents=True, exist_ok=True)
    overlay_paths: list[Path] = []

    if chosen == "playwright":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = _launch_playwright_browser(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                for scene in scenes:
                    out_path = output_dir / f"scene_{scene.scene_number}.png"
                    html_doc = build_overlay_html(
                        subtitle_text=scene.burmese_narration,
                        watermark_text=watermark_text,
                        font_path=font_path,
                        width=width,
                        height=height,
                        top_banner_text=top_banner_text,
                    )
                    page.set_content(html_doc, wait_until="load")
                    page.evaluate("() => document.fonts.ready")
                    page.screenshot(path=str(out_path), omit_background=True, type="png")
                    overlay_paths.append(out_path)
            finally:
                browser.close()
        return overlay_paths

    if font_path is None:
        raise FileNotFoundError("Myanmar font not found.")
    for scene in scenes:
        out_path = output_dir / f"scene_{scene.scene_number}.png"
        _render_single_pillow_overlay(
            subtitle_text=scene.burmese_narration,
            out_path=out_path,
            watermark_text=watermark_text,
            font_path=font_path,
            width=width,
            height=height,
            top_banner_text=top_banner_text,
        )
        overlay_paths.append(out_path)
    return overlay_paths
