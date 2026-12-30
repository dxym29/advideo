"""Render transparent 1080x1920 PNG overlays with Burmese subtitles and red watermark.

Uses Playwright (HTML/CSS via Chromium HarfBuzz shaping) as primary renderer, with
Pillow + libraqm as an optional fallback when libraqm is available. Never uses
MoviePy TextClip for Myanmar Unicode text.
"""

from __future__ import annotations

import base64
import html
import importlib.util
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from src.config import (
    DEFAULT_WATERMARK_TEXT,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    discover_myanmar_font,
)
from src.script_generator import Scene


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


def build_overlay_html(
    subtitle_text: str,
    watermark_text: str = DEFAULT_WATERMARK_TEXT,
    font_path: Path | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    top_banner_text: str = "",
) -> str:
    """Build a transparent 1080x1920 HTML/CSS layout with optional top banner, Burmese subtitle, and red watermark."""
    escaped_sub = html.escape(subtitle_text.strip())
    escaped_wm = html.escape(watermark_text.strip())
    clean_banner = top_banner_text.strip()
    banner_html = ""
    if clean_banner:
        escaped_banner = html.escape(clean_banner)
        banner_html = (
            '<div class="top-vignette"></div>'
            '<div class="top-banner-wrap">'
            f'<div class="top-banner">{escaped_banner}</div>'
            "</div>"
        )
    font_face_css = _build_font_face_css(font_path)

    # Adjust font size slightly for longer narration lines so it always fits comfortably
    char_count = len(subtitle_text.strip())
    if char_count > 160:
        font_size = 38
    elif char_count > 115:
        font_size = 42
    else:
        font_size = 46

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

    /* Optional top promo banner */
    .top-vignette {{
      position: absolute;
      left: 0;
      right: 0;
      top: 0;
      height: 300px;
      background: linear-gradient(
        to bottom,
        rgba(0, 0, 0, 0.58) 0%,
        rgba(0, 0, 0, 0.0) 100%
      );
    }}

    .top-banner-wrap {{
      position: absolute;
      left: 48px;
      right: 48px;
      top: 96px;
      display: flex;
      justify-content: center;
      align-items: center;
    }}

    .top-banner {{
      display: inline-block;
      padding: 18px 38px 22px 38px;
      border-radius: 999px;
      background: linear-gradient(135deg, rgba(220, 38, 38, 0.94) 0%, rgba(153, 27, 27, 0.94) 100%);
      border: 3px solid rgba(255, 255, 255, 0.85);
      box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55), 0 0 22px rgba(239, 68, 68, 0.45);
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: 40px;
      font-weight: 800;
      line-height: 1.45;
      color: #FFFFFF;
      text-align: center;
      text-shadow: 0 3px 10px rgba(0, 0, 0, 0.85);
    }}

    /* Subtle bottom gradient vignette so white subtitle and red watermark always pop */
    .bottom-vignette {{
      position: absolute;
      left: 0;
      right: 0;
      bottom: 0;
      height: 760px;
      background: linear-gradient(
        to top,
        rgba(0, 0, 0, 0.82) 0%,
        rgba(0, 0, 0, 0.45) 48%,
        rgba(0, 0, 0, 0.0) 100%
      );
    }}

    /* Lower-third safe zone subtitle container */
    .subtitle-wrap {{
      position: absolute;
      left: 64px;
      right: 64px;
      bottom: 230px;
      display: flex;
      justify-content: center;
      align-items: flex-end;
    }}

    .subtitle-box {{
      width: 100%;
      padding: 32px 40px 36px 40px;
      border-radius: 26px;
      background: rgba(10, 12, 22, 0.72);
      border: 2px solid rgba(255, 255, 255, 0.16);
      box-shadow: 0 18px 48px rgba(0, 0, 0, 0.55);
      text-align: center;
    }}

    .subtitle-text {{
      font-family: 'LocalMyanmarFont', 'Noto Sans Myanmar', 'Pyidaungsu', 'Myanmar Text', sans-serif;
      font-size: {font_size}px;
      font-weight: 700;
      line-height: 1.78;
      color: #FFFFFF;
      text-shadow:
        0 3px 10px rgba(0, 0, 0, 0.95),
        0 0 2px rgba(0, 0, 0, 0.9);
      word-break: break-word;
      overflow-wrap: anywhere;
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


def _render_overlays_playwright(
    scenes: list[Scene],
    output_dir: Path,
    watermark_text: str,
    font_path: Path | None,
    width: int,
    height: int,
    top_banner_text: str = "",
) -> list[Path]:
    """Render all scene overlays using a single Playwright headless Chromium session."""
    from playwright.sync_api import sync_playwright

    output_dir.mkdir(parents=True, exist_ok=True)
    overlay_paths: list[Path] = []

    with sync_playwright() as p:
        browser = _launch_playwright_browser(p)
        try:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            for scene in scenes:
                out_path = output_dir / f"scene_{scene.scene_number}.png"
                html_content = build_overlay_html(
                    subtitle_text=scene.burmese_narration,
                    watermark_text=watermark_text,
                    font_path=font_path,
                    width=width,
                    height=height,
                    top_banner_text=top_banner_text,
                )
                page.set_content(html_content, wait_until="load")
                page.evaluate("() => document.fonts.ready")
                page.screenshot(path=str(out_path), omit_background=True, type="png")
                print(f"  [Scene {scene.scene_number}/{len(scenes)}] Overlay PNG (Playwright) -> {out_path}")
                overlay_paths.append(out_path)
        finally:
            browser.close()

    return overlay_paths


def _wrap_text_pillow(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    """Wrap Burmese/Unicode text by measuring rendered width (handles spaces and unspaced Burmese)."""
    words = text.split(" ")
    lines: list[str] = []
    current = ""

    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        bbox = draw.textbbox((0, 0), candidate, font=font, language="my")
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            # If single token exceeds max_width (common in unspaced Burmese), split by character clusters
            token_bbox = draw.textbbox((0, 0), word, font=font, language="my")
            if (token_bbox[2] - token_bbox[0]) <= max_width:
                current = word
            else:
                chunk = ""
                for ch in word:
                    test_chunk = chunk + ch
                    ch_bbox = draw.textbbox((0, 0), test_chunk, font=font, language="my")
                    if (ch_bbox[2] - ch_bbox[0]) <= max_width or not chunk:
                        chunk = test_chunk
                    else:
                        lines.append(chunk)
                        chunk = ch
                current = chunk

    if current:
        lines.append(current)
    return lines


def _render_overlays_pillow_raqm(
    scenes: list[Scene],
    output_dir: Path,
    watermark_text: str,
    font_path: Path | None,
    width: int,
    height: int,
    top_banner_text: str = "",
) -> list[Path]:
    """Render transparent 1080x1920 PNG overlays using Pillow with libraqm shaping."""
    if not features.check("raqm"):
        raise RuntimeError(
            "Pillow တွင် libraqm မပါဝင်သောကြောင့် မြန်မာစာ ပုံပျက်နိုင်ပါသည်။ "
            "Playwright (`pip install playwright && playwright install chromium`) ကို အသုံးပြုပါ။"
        )
    if font_path is None or not font_path.is_file():
        raise FileNotFoundError(
            "Myanmar font (NotoSansMyanmar-Bold.ttf သို့မဟုတ် Pyidaungsu) မတွေ့ပါ။ "
            "`fonts/` folder ထဲသို့ ထည့်ပေးပါ။"
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    overlay_paths: list[Path] = []
    wm_font = ImageFont.truetype(str(font_path), 42, layout_engine=ImageFont.Layout.RAQM)

    for scene in scenes:
        out_path = output_dir / f"scene_{scene.scene_number}.png"
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)

        clean_banner = top_banner_text.strip()
        if clean_banner:
            banner_font = ImageFont.truetype(str(font_path), 40, layout_engine=ImageFont.Layout.RAQM)
            b_bbox = draw.textbbox((0, 0), clean_banner, font=banner_font, language="my")
            b_w = b_bbox[2] - b_bbox[0]
            b_h = b_bbox[3] - b_bbox[1]
            b_pad_x, b_pad_y = 38, 22
            bx1 = (width - b_w) // 2 - b_pad_x
            bx2 = (width + b_w) // 2 + b_pad_x
            by1 = 96
            by2 = by1 + b_h + 2 * b_pad_y
            draw.rounded_rectangle(
                [(bx1, by1), (bx2, by2)],
                radius=999,
                fill=(200, 32, 32, 238),
                outline=(255, 255, 255, 220),
                width=3,
            )
            draw.text(
                ((width - b_w) // 2, by1 + b_pad_y - b_bbox[1]),
                clean_banner,
                font=banner_font,
                fill=(255, 255, 255, 255),
                language="my",
            )

        char_count = len(scene.burmese_narration)
        sub_size = 38 if char_count > 160 else (42 if char_count > 115 else 46)
        sub_font = ImageFont.truetype(str(font_path), sub_size, layout_engine=ImageFont.Layout.RAQM)

        box_margin_x = 64
        pad_x = 40
        pad_y = 34
        max_text_w = width - 2 * (box_margin_x + pad_x)
        lines = _wrap_text_pillow(scene.burmese_narration, sub_font, max_text_w, draw)

        line_height = int(sub_size * 1.75)
        text_block_h = max(line_height, len(lines) * line_height)
        box_bottom = height - 230
        box_top = box_bottom - text_block_h - 2 * pad_y

        draw.rounded_rectangle(
            [(box_margin_x, box_top), (width - box_margin_x, box_bottom)],
            radius=26,
            fill=(10, 12, 22, 185),
            outline=(255, 255, 255, 42),
            width=2,
        )

        y = box_top + pad_y
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=sub_font, language="my")
            line_w = bbox[2] - bbox[0]
            x = (width - line_w) // 2
            draw.text((x + 2, y + 3), line, font=sub_font, fill=(0, 0, 0, 220), language="my")
            draw.text((x, y), line, font=sub_font, fill=(255, 255, 255, 255), language="my")
            y += line_height

        # Red watermark at bottom
        wm_text = watermark_text.upper()
        wm_bbox = draw.textbbox((0, 0), wm_text, font=wm_font)
        wm_w = wm_bbox[2] - wm_bbox[0]
        wm_x = (width - wm_w) // 2
        wm_y = height - 134
        draw.text(
            (wm_x, wm_y),
            wm_text,
            font=wm_font,
            fill=(255, 30, 45, 255),
            stroke_width=3,
            stroke_fill=(0, 0, 0, 230),
        )

        canvas.save(out_path, format="PNG")
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Overlay PNG (Pillow+raqm) -> {out_path}")
        overlay_paths.append(out_path)

    return overlay_paths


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
    """Render transparent 1080x1920 PNG overlays for all 5 scenes."""
    font_path = discover_myanmar_font(fonts_dir=fonts_dir, explicit_font=explicit_font)
    if font_path:
        print(f"  Using Myanmar font: {font_path}")
    else:
        print("  Warning: Local Myanmar TTF not found; relying on system/browser fonts.")

    has_playwright = importlib.util.find_spec("playwright") is not None
    has_raqm = bool(features.check("raqm"))

    chosen = engine.lower()
    if chosen == "auto":
        if has_playwright:
            chosen = "playwright"
        elif has_raqm:
            chosen = "pillow"
        else:
            raise RuntimeError(
                "မြန်မာစာတန်းထိုး ပုံထုတ်ရန် Playwright သို့မဟုတ် Pillow (raqm) လိုအပ်ပါသည်။\n"
                "အကြံပြုနည်း: `pip install playwright` ပြီးနောက် `playwright install chromium` run ပေးပါ။"
            )

    if chosen == "playwright":
        return _render_overlays_playwright(
            scenes=scenes,
            output_dir=output_dir,
            watermark_text=watermark_text,
            font_path=font_path,
            width=width,
            height=height,
            top_banner_text=top_banner_text,
        )
    if chosen == "pillow":
        return _render_overlays_pillow_raqm(
            scenes=scenes,
            output_dir=output_dir,
            watermark_text=watermark_text,
            font_path=font_path,
            width=width,
            height=height,
            top_banner_text=top_banner_text,
        )

    raise ValueError(f"Unsupported overlay engine: {engine}. Choose 'auto', 'playwright', or 'pillow'.")
