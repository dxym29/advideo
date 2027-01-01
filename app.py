#!/usr/bin/env python3
"""Local Web UI for the Burmese Webnovel 50s 9:16 Recap Ad Video Generator.

Workflow:
  Step 1: Paste Burmese Synopsis & Chapter 1 -> Generate 50s recap script (5 × 10s) & 5 image prompts.
  Step 2: Copy each prompt, generate 5 images externally, and import/upload all 5 images back.
  Step 3: Render final 1080x1920 30fps H.264 recap video with Nara Mini v1 TTS, Myanmar subtitles,
          red watermark (MMNOVELCOMIC.COM), Ken Burns zoom-in, and optional BGM.

Zero extra web framework dependencies — uses Python's built-in ThreadingHTTPServer.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

from src.config import (
    AVAILABLE_EDGE_VOICES,
    AVAILABLE_GEMINI_MODELS,
    AVAILABLE_NARA_VOICES,
    DEFAULT_BGM_VOLUME,
    DEFAULT_TOP_BANNER_TEXT,
    DEFAULT_TTS_ENGINE,
    DEFAULT_TTS_VOICE,
    DEFAULT_WATERMARK_TEXT,
    DEFAULT_ZOOM_STRENGTH,
    PROJECT_ROOT,
    SCENE_COUNT,
    VIDEO_FPS,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    PipelineConfig,
    discover_myanmar_font,
    normalize_gemini_model,
    resolve_gemini_api_key,
    resolve_gemini_models,
)
from src.bgm_generator import ensure_default_bgm
from src.input_loader import NovelInput
from src.overlay_renderer import (
    build_intro_cover_composite,
    render_intro_cover_overlay,
    render_timed_scene_overlays,
)
from src.script_generator import PromoScript, Scene, generate_promo_script, load_promo_script
from src.tts_generator import generate_all_scene_audio
from src.video_composer import SceneAsset, TimedOverlay, compose_promo_video

UI_HTML_PATH = PROJECT_ROOT / "src" / "ui" / "index.html"
UPLOADED_BGM_NAME = "bgm_uploaded.mp3"
COVER_IMAGE_NAME = "cover.jpg"
DEFAULT_INTRO_DURATION = 2.0


def _configure_console_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


class RenderState:
    """Thread-safe state tracker for background video rendering."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.status: str = "idle"  # idle | running | done | error
        self.step: str = ""
        self.progress: int = 0
        self.logs: list[str] = []
        self.error: str = ""
        self.video_url: str = ""
        self.duration: float = 0.0
        self.elapsed: float = 0.0

    def reset_running(self, step: str) -> None:
        with self._lock:
            self.status = "running"
            self.step = step
            self.progress = 5
            self.logs = [step]
            self.error = ""
            self.video_url = ""
            self.duration = 0.0
            self.elapsed = 0.0

    def update(self, step: str, progress: int, log_line: str | None = None) -> None:
        with self._lock:
            self.step = step
            self.progress = max(0, min(100, progress))
            if log_line:
                self.logs.append(log_line)

    def complete(self, video_url: str, duration: float, elapsed: float) -> None:
        with self._lock:
            self.status = "done"
            self.step = "ဗီဒီယို ထုတ်လုပ်ပြီးစီးပါပြီ!"
            self.progress = 100
            self.video_url = video_url
            self.duration = duration
            self.elapsed = elapsed
            self.logs.append(f"Done in {elapsed:.1f}s (duration: {duration:.2f}s)")

    def fail(self, error_msg: str) -> None:
        with self._lock:
            self.status = "error"
            self.step = "Error ဖြစ်ပွားပါသည်"
            self.error = error_msg
            self.logs.append(f"ERROR: {error_msg}")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "status": self.status,
                "step": self.step,
                "progress": self.progress,
                "logs": list(self.logs[-30:]),
                "error": self.error,
                "video_url": self.video_url,
                "duration": self.duration,
                "elapsed": self.elapsed,
            }


RENDER_STATE = RenderState()


def _decode_data_url(data_url: str) -> tuple[str, bytes]:
    """Decode a base64 data URL into (mime_type, raw_bytes)."""
    match = re.match(r"^data:([^;]+);base64,(.+)$", data_url, flags=re.DOTALL)
    if not match:
        raise ValueError("Invalid file upload format (expected base64 data URL).")
    mime = match.group(1).strip().lower()
    raw = base64.b64decode(match.group(2))
    return mime, raw


def _save_uploaded_scene_image(config: PipelineConfig, scene_number: int, data_url: str) -> Path:
    """Validate, center-crop to 1080x1920 RGB, and save an imported scene image."""
    if scene_number < 1 or scene_number > SCENE_COUNT:
        raise ValueError(f"Scene number must be between 1 and {SCENE_COUNT}.")
    _, raw_bytes = _decode_data_url(data_url)
    if len(raw_bytes) < 200:
        raise ValueError("Uploaded image file is empty or invalid.")

    config.ensure_dirs()
    target_path = config.images_dir / f"scene_{scene_number}.jpg"
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        rgb = img.convert("RGB")
        fitted = ImageOps.fit(
            rgb,
            (config.width, config.height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        fitted.save(target_path, format="JPEG", quality=95)
    return target_path


def _save_uploaded_cover_image(config: PipelineConfig, data_url: str) -> Path:
    """Validate and save the uploaded book cover image (preserving its aspect ratio for framed intro layout)."""
    _, raw_bytes = _decode_data_url(data_url)
    if len(raw_bytes) < 200:
        raise ValueError("Uploaded book cover image is empty or invalid.")

    config.ensure_dirs()
    target_path = config.images_dir / COVER_IMAGE_NAME
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        rgb = img.convert("RGB")
        rgb.thumbnail((1400, 2000), Image.Resampling.LANCZOS)
        rgb.save(target_path, format="JPEG", quality=95)
    return target_path


def _find_active_bgm(config: PipelineConfig, allow_auto: bool = False) -> Path | None:
    uploaded = config.output_dir / UPLOADED_BGM_NAME
    if uploaded.is_file():
        return uploaded
    if config.bgm_path.is_file():
        return config.bgm_path
    if allow_auto:
        return ensure_default_bgm(config.output_dir)
    return None


def _run_render_worker(payload: dict[str, Any], config: PipelineConfig) -> None:
    started = time.perf_counter()
    try:
        RENDER_STATE.reset_running("Scene script နှင့် ပုံ ၅ ပုံကို စစ်ဆေးနေပါသည်...")

        raw_scenes = payload.get("scenes") or []
        if len(raw_scenes) != SCENE_COUNT:
            raise ValueError(f"Scene အရေအတွက် {SCENE_COUNT} ခု အတိအကျ လိုအပ်ပါသည်။")

        scenes: list[Scene] = []
        for idx, item in enumerate(raw_scenes, start=1):
            narration = str(item.get("burmese_narration", "")).strip()
            prompt = str(item.get("image_prompt", "")).strip() or "Anime manhwa fantasy scene, no text"
            if len(narration) < 5:
                raise ValueError(f"Scene {idx} ရဲ့ မြန်မာဇာတ်ကြောင်းပြော စာသား အလွန်တိုနေပါသည်။")
            scenes.append(
                Scene(
                    scene_number=idx,
                    burmese_narration=narration,
                    image_prompt=prompt,
                )
            )

        title = str(payload.get("title") or "Webnovel Recap Ad").strip() or "Webnovel Recap Ad"
        hook_title = str(payload.get("hook_title") or "").strip()
        script = PromoScript(title=title, hook_title=hook_title, scenes=scenes)
        config.ensure_dirs()
        config.script_json_path.write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        image_paths: list[Path] = []
        missing: list[int] = []
        for idx in range(1, SCENE_COUNT + 1):
            p = config.images_dir / f"scene_{idx}.jpg"
            if not p.is_file():
                missing.append(idx)
            image_paths.append(p)
        if missing:
            raise FileNotFoundError(
                f"Scene {missing} အတွက် ပုံ မထည့်ရသေးပါ။ ပုံ ၅ ပုံစလုံး import လုပ်ပေးပါ။"
            )

        tts_engine = str(payload.get("tts_engine") or config.tts_engine).strip().lower()
        tts_voice = str(payload.get("voice") or config.tts_voice).strip()
        tts_rate = str(payload.get("rate") or config.tts_rate).strip()
        watermark = str(payload.get("watermark") or config.watermark_text).strip() or DEFAULT_WATERMARK_TEXT
        show_top_banner = bool(payload.get("show_top_banner", False))
        top_banner_text = (
            str(payload.get("top_banner_text") or DEFAULT_TOP_BANNER_TEXT).strip()
            if show_top_banner
            else ""
        )
        video_engine = str(payload.get("video_engine") or "auto").strip().lower()
        overlay_engine = str(payload.get("overlay_engine") or "auto").strip().lower()
        use_bgm = bool(payload.get("use_bgm", True))

        try:
            zoom_strength = max(0.0, min(0.5, float(payload.get("zoom_strength", config.zoom_strength))))
        except (TypeError, ValueError):
            zoom_strength = DEFAULT_ZOOM_STRENGTH

        try:
            bgm_volume = max(0.0, min(1.0, float(payload.get("bgm_volume", config.bgm_volume))))
        except (TypeError, ValueError):
            bgm_volume = DEFAULT_BGM_VOLUME

        nara_dir_raw = str(payload.get("nara_dir") or "").strip()
        nara_model_dir = Path(nara_dir_raw) if nara_dir_raw else config.nara_model_dir

        # Step 1: TTS Audio
        RENDER_STATE.update(
            f"မြန်မာအသံထုတ်နေပါသည် ({tts_engine}: {tts_voice})...",
            22,
            f"Generating TTS audio via {tts_engine} ({tts_voice})...",
        )
        audio_items = generate_all_scene_audio(
            scenes=script.scenes,
            output_dir=config.audio_dir,
            voice=tts_voice,
            rate=tts_rate,
            engine=tts_engine,
            nara_model_dir=nara_model_dir,
            nara_threads=config.nara_threads,
        )
        total_dur = sum(a.duration for a in audio_items)
        RENDER_STATE.update(
            f"အသံဖိုင် ၅ ခု ထုတ်ပြီးပါပြီ (စုစုပေါင်း {total_dur:.1f}s)",
            52,
            f"TTS complete: {total_dur:.2f}s total",
        )

        # Step 2: Single-line timed Burmese subtitles + optional 2s book-cover intro overlay
        RENDER_STATE.update(
            "မြန်မာစာတန်းထိုး (တစ်ကြောင်းချင်း) နှင့် Watermark PNG များ ထုတ်နေပါသည်...",
            62,
            f"Rendering single-line timed overlays (watermark: {watermark})...",
        )
        scene_durations = [a.duration for a in audio_items]
        cues_by_scene = render_timed_scene_overlays(
            scenes=script.scenes,
            scene_durations=scene_durations,
            output_dir=config.overlays_dir,
            watermark_text=watermark,
            fonts_dir=config.fonts_dir,
            explicit_font=config.font_path,
            engine=overlay_engine,
            width=config.width,
            height=config.height,
            top_banner_text=top_banner_text,
        )

        assets: list[SceneAsset] = []
        intro_dur = 0.0
        cover_path = config.images_dir / COVER_IMAGE_NAME
        if cover_path.is_file():
            try:
                intro_dur = max(1.0, min(5.0, float(payload.get("intro_duration", DEFAULT_INTRO_DURATION))))
            except (TypeError, ValueError):
                intro_dur = DEFAULT_INTRO_DURATION

            RENDER_STATE.update(
                f"စာအုပ် Cover Intro ({intro_dur:.1f}s) ဖန်တီးနေပါသည်...",
                70,
                f"Building {intro_dur:.1f}s book cover intro card (hook: {hook_title or title})...",
            )
            intro_bg = build_intro_cover_composite(
                cover_image_path=cover_path,
                output_path=config.images_dir / "intro_composite.jpg",
                width=config.width,
                height=config.height,
            )
            intro_ov = render_intro_cover_overlay(
                output_path=config.overlays_dir / "intro_overlay.png",
                book_title=title,
                hook_title=hook_title,
                watermark_text=watermark,
                fonts_dir=config.fonts_dir,
                explicit_font=config.font_path,
                engine=overlay_engine,
                width=config.width,
                height=config.height,
                top_banner_text=top_banner_text,
            )
            assets.append(
                SceneAsset(
                    scene_number=0,
                    image_path=intro_bg,
                    duration=intro_dur,
                    overlay_path=intro_ov,
                    audio_path=None,
                )
            )

        for sc, img_path, aud in zip(script.scenes, image_paths, audio_items):
            cues = cues_by_scene.get(sc.scene_number, [])
            timed = [
                TimedOverlay(overlay_path=c.overlay_path, start=c.start, end=c.end)
                for c in cues
            ]
            assets.append(
                SceneAsset(
                    scene_number=sc.scene_number,
                    image_path=img_path,
                    audio_path=aud.audio_path,
                    duration=aud.duration,
                    timed_overlays=timed,
                )
            )

        total_dur_with_intro = total_dur + intro_dur

        bgm_file = _find_active_bgm(config, allow_auto=True) if use_bgm else None
        bgm_note = f" + BGM ({bgm_file.name})" if bgm_file else ""
        RENDER_STATE.update(
            f"Final Recap Video ပေါင်းစပ်နေပါသည် (1080x1920, 30fps, H.264{bgm_note})...",
            78,
            f"Composing output_promo.mp4 via {video_engine}{bgm_note}...",
        )

        compose_promo_video(
            assets=assets,
            output_path=config.final_video_path,
            bgm_path=bgm_file,
            bgm_volume=bgm_volume,
            width=config.width,
            height=config.height,
            fps=config.fps,
            zoom_strength=zoom_strength,
            engine=video_engine,
        )

        elapsed = time.perf_counter() - started
        RENDER_STATE.complete(
            video_url=f"/media/video?t={int(time.time())}",
            duration=total_dur_with_intro,
            elapsed=elapsed,
        )
    except Exception as exc:
        traceback.print_exc()
        RENDER_STATE.fail(str(exc))


def _build_handler(config: PipelineConfig):
    class PromoUIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep terminal output quiet and readable
            return

        def _send_json(self, data: dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            # Cap upload at 50 MB per request
            if length > 50 * 1024 * 1024:
                raise ValueError("Payload too large (max 50 MB).")
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_file_with_range(
            self,
            file_path: Path,
            content_type: str,
            download_name: str | None = None,
        ) -> None:
            if not file_path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "File not found")
                return

            file_size = file_path.stat().st_size
            range_header = self.headers.get("Range")

            start = 0
            end = file_size - 1
            status_code = HTTPStatus.OK

            if range_header and range_header.startswith("bytes="):
                byte_range = range_header[6:].split(",")[0].strip()
                if "-" in byte_range:
                    s_part, e_part = byte_range.split("-", 1)
                    if s_part:
                        start = int(s_part)
                    if e_part:
                        end = min(file_size - 1, int(e_part))
                    if start >= file_size or start > end:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.send_header("Content-Range", f"bytes */{file_size}")
                        self.end_headers()
                        return
                    status_code = HTTPStatus.PARTIAL_CONTENT

            content_length = end - start + 1
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(content_length))
            self.send_header("Cache-Control", "no-store")
            if status_code == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            self.end_headers()

            with file_path.open("rb") as f:
                f.seek(start)
                remaining = content_length
                chunk_size = 64 * 1024
                while remaining > 0:
                    data = f.read(min(chunk_size, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)

            if path in ("/", "/index.html"):
                if not UI_HTML_PATH.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "UI template missing")
                    return
                html_bytes = UI_HTML_PATH.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/config":
                font_path = discover_myanmar_font(config.fonts_dir, config.font_path)
                active_bgm = _find_active_bgm(config)

                existing_script = None
                if config.script_json_path.is_file():
                    try:
                        existing_script = load_promo_script(config.script_json_path).model_dump()
                    except Exception:
                        existing_script = None

                existing_images: dict[str, str] = {}
                for i in range(1, SCENE_COUNT + 1):
                    img_p = config.images_dir / f"scene_{i}.jpg"
                    if img_p.is_file():
                        existing_images[str(i)] = f"/media/images/scene_{i}.jpg?t={int(img_p.stat().st_mtime)}"

                has_cover = (config.images_dir / COVER_IMAGE_NAME).is_file()
                cover_url = (
                    f"/media/cover?t={int((config.images_dir / COVER_IMAGE_NAME).stat().st_mtime)}"
                    if has_cover
                    else ""
                )

                has_video = config.final_video_path.is_file()
                video_url = (
                    f"/media/video?t={int(config.final_video_path.stat().st_mtime)}" if has_video else ""
                )

                self._send_json(
                    {
                        "gemini_key_ready": bool(resolve_gemini_api_key()),
                        "gemini_models": list(AVAILABLE_GEMINI_MODELS),
                        "tts_engine_default": config.tts_engine or DEFAULT_TTS_ENGINE,
                        "tts_voice_default": config.tts_voice or DEFAULT_TTS_VOICE,
                        "nara_voices": list(AVAILABLE_NARA_VOICES),
                        "edge_voices": list(AVAILABLE_EDGE_VOICES),
                        "nara_dir_default": str(config.nara_model_dir),
                        "watermark_default": config.watermark_text or DEFAULT_WATERMARK_TEXT,
                        "top_banner_default": DEFAULT_TOP_BANNER_TEXT,
                        "bgm_volume_default": config.bgm_volume,
                        "zoom_strength_default": config.zoom_strength,
                        "active_bgm_name": active_bgm.name if active_bgm else "Auto Cinematic BGM (Built-in)",
                        "font_name": font_path.name if font_path else "",
                        "video_spec": f"{VIDEO_WIDTH}x{VIDEO_HEIGHT} @ {VIDEO_FPS}fps",
                        "existing_script": existing_script,
                        "existing_images": existing_images,
                        "existing_cover_url": cover_url,
                        "existing_video_url": video_url,
                    }
                )
                return

            if path == "/api/job-status":
                self._send_json(RENDER_STATE.snapshot())
                return

            if path == "/media/cover":
                cover_path = config.images_dir / COVER_IMAGE_NAME
                self._serve_file_with_range(cover_path, "image/jpeg")
                return

            if path.startswith("/media/images/"):
                name = Path(path).name
                if not re.match(r"^scene_[1-5]\.jpg$", name):
                    self.send_error(HTTPStatus.NOT_FOUND, "Image not found")
                    return
                img_path = config.images_dir / name
                self._serve_file_with_range(img_path, "image/jpeg")
                return

            if path == "/media/video":
                download_flag = query.get("download", ["0"])[0] == "1"
                dl_name = config.final_video_path.name if download_flag else None
                mime = mimetypes.guess_type(str(config.final_video_path))[0] or "video/mp4"
                self._serve_file_with_range(config.final_video_path, mime, download_name=dl_name)
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                if path == "/api/generate-script":
                    body = self._read_json_body()
                    synopsis = str(body.get("synopsis", "")).strip()
                    chapter_1 = str(body.get("chapter_1", "")).strip()
                    selected_model = str(body.get("model", "auto")).strip()

                    if not synopsis or not chapter_1:
                        self._send_json(
                            {"error": "Synopsis နှင့် Chapter 1 နှစ်ခုစလုံး ထည့်ပေးပါ။"},
                            status=400,
                        )
                        return

                    if selected_model and selected_model.lower() != "auto":
                        models = resolve_gemini_models(preferred_model=normalize_gemini_model(selected_model))
                    else:
                        models = resolve_gemini_models()

                    config.ensure_dirs()
                    novel = NovelInput(synopsis=synopsis, chapter_1=chapter_1)
                    script = generate_promo_script(
                        novel=novel,
                        api_key=resolve_gemini_api_key(),
                        models=models,
                        save_path=config.script_json_path,
                    )
                    self._send_json({"ok": True, "script": script.model_dump()})
                    return

                if path == "/api/upload-cover":
                    body = self._read_json_body()
                    data_url = str(body.get("data_url", ""))
                    saved = _save_uploaded_cover_image(config, data_url)
                    self._send_json(
                        {
                            "ok": True,
                            "url": f"/media/cover?t={int(time.time() * 1000)}",
                        }
                    )
                    return

                if path == "/api/clear-cover":
                    cover_path = config.images_dir / COVER_IMAGE_NAME
                    if cover_path.is_file():
                        cover_path.unlink()
                    self._send_json({"ok": True})
                    return

                if path == "/api/upload-image":
                    body = self._read_json_body()
                    scene_number = int(body.get("scene_number", 0))
                    data_url = str(body.get("data_url", ""))
                    saved = _save_uploaded_scene_image(config, scene_number, data_url)
                    self._send_json(
                        {
                            "ok": True,
                            "scene_number": scene_number,
                            "url": f"/media/images/{saved.name}?t={int(time.time() * 1000)}",
                        }
                    )
                    return

                if path == "/api/upload-bgm":
                    body = self._read_json_body()
                    data_url = str(body.get("data_url", ""))
                    filename = str(body.get("filename", "bgm.mp3")).strip()
                    _, raw = _decode_data_url(data_url)
                    if len(raw) < 1000:
                        raise ValueError("Uploaded BGM audio file is too small or invalid.")
                    config.ensure_dirs()
                    bgm_target = config.output_dir / UPLOADED_BGM_NAME
                    bgm_target.write_bytes(raw)
                    self._send_json({"ok": True, "name": filename or UPLOADED_BGM_NAME})
                    return

                if path == "/api/clear-bgm":
                    uploaded = config.output_dir / UPLOADED_BGM_NAME
                    if uploaded.is_file():
                        uploaded.unlink()
                    self._send_json({"ok": True})
                    return

                if path == "/api/render-video":
                    snap = RENDER_STATE.snapshot()
                    if snap["status"] == "running":
                        self._send_json(
                            {"error": "ဗီဒီယိုတစ်ခု ထုတ်လုပ်နေဆဲဖြစ်ပါသည်။ ခဏစောင့်ပေးပါ။"},
                            status=409,
                        )
                        return
                    body = self._read_json_body()
                    worker = threading.Thread(
                        target=_run_render_worker,
                        args=(body, config),
                        daemon=True,
                    )
                    worker.start()
                    self._send_json({"ok": True, "status": "running"})
                    return

                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=400)

    return PromoUIHandler


def main() -> None:
    _configure_console_utf8()
    parser = argparse.ArgumentParser(description="Burmese Webnovel 50s Recap Ad Video Studio (Web UI)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    config = PipelineConfig()
    config.ensure_dirs()

    server = ThreadingHTTPServer((args.host, args.port), _build_handler(config))
    url = f"http://{args.host}:{args.port}"
    print("=" * 64)
    print("  Burmese Webnovel Recap Ad Studio (Web UI)")
    print(f"  Open in browser: {url}")
    print(f"  Windows GEMINI_API_KEY detected: {bool(resolve_gemini_api_key())}")
    print("  Press Ctrl+C to stop the server.")
    print("=" * 64)

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
