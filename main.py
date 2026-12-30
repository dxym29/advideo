#!/usr/bin/env python3
"""Burmese Novel Promo Video Generator (9:16 Vertical 1080x1920, ~40s).

Usage:
    python main.py                        # Read from input.txt and generate output_promo.mp4
    python main.py --interactive          # Enter synopsis & chapter_1 directly in terminal
    python main.py --voice ko-banyar      # Use Nara Mini v1 voice (shoon, thazin, ko-banyar, htet-myat)
    python main.py --from-script output/script.json
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from src.bgm_generator import ensure_default_bgm
from src.config import (
    AVAILABLE_EDGE_VOICES,
    AVAILABLE_GEMINI_MODELS,
    AVAILABLE_NARA_VOICES,
    DEFAULT_BGM_VOLUME,
    DEFAULT_TOP_BANNER_TEXT,
    DEFAULT_ZOOM_STRENGTH,
    PROJECT_ROOT,
    PipelineConfig,
    normalize_gemini_model,
    resolve_gemini_models,
)
from src.image_generator import generate_all_scene_images
from src.input_loader import load_novel_input
from src.overlay_renderer import render_all_overlays
from src.script_generator import generate_promo_script, load_promo_script
from src.tts_generator import generate_all_scene_audio
from src.video_composer import SceneAsset, compose_promo_video


def _configure_console_utf8() -> None:
    """Ensure Windows terminals print Burmese Unicode cleanly."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="မြန်မာဝတ္ထု Synopsis နှင့် Chapter 1 မှ စက္ကန့် ၄၀ ဝန်းကျင် 9:16 Promo Video အလိုအလျောက် ထုတ်ပေးသည့် Tool",
    )
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        default=PROJECT_ROOT / "input.txt",
        help="Synopsis နှင့် Chapter 1 ပါဝင်သော input ဖိုင်လမ်းကြောင်း (Default: input.txt)",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="input.txt မသုံးဘဲ Terminal မှ တိုက်ရိုက် စာသားရိုက်ထည့်ရန်",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=PROJECT_ROOT / "output_promo.mp4",
        help="ထွက်လာမည့် ဗီဒီယိုဖိုင်အမည် (Default: output_promo.mp4)",
    )
    parser.add_argument(
        "-m",
        "--model",
        type=str,
        default=None,
        help=(
            "သုံးမည့် Gemini model ရွေးရန် (Default fallback chain: "
            + " -> ".join(AVAILABLE_GEMINI_MODELS)
            + " | ဥပမာ: 3.6-flash, 3.8-flash, 3.1-flash-lite, 3.5-flash-lite)"
        ),
    )
    parser.add_argument(
        "--no-model-fallback",
        action="store_true",
        help="--model ဖြင့် ရွေးထားသော model တစ်ခုတည်းသာ သုံးပြီး အခြား model သို့ fallback မလုပ်ရန်",
    )
    parser.add_argument(
        "--tts-engine",
        choices=["nara", "edge"],
        default=None,
        help="မြန်မာ TTS engine ရွေးရန် (Default: nara = YeeNyunn/nara-mini-v1 | fallback: edge)",
    )
    parser.add_argument(
        "--voice",
        type=str,
        default=None,
        help=(
            "မြန်မာ TTS အသံရွေးချယ်ရန် — Nara Mini v1: "
            + ", ".join(AVAILABLE_NARA_VOICES)
            + " | edge-tts: "
            + ", ".join(AVAILABLE_EDGE_VOICES)
        ),
    )
    parser.add_argument(
        "--nara-dir",
        type=Path,
        default=None,
        help="Nara Mini v1 model folder လမ်းကြောင်း (Default: models/nara-mini-v1)",
    )
    parser.add_argument(
        "--nara-threads",
        type=int,
        default=None,
        help="Nara Mini v1 ONNX CPU thread အရေအတွက် (Optional)",
    )
    parser.add_argument(
        "--rate",
        type=str,
        default=None,
        help="edge-tts အတွက် စကားပြောနှုန်း ချိန်ညှိရန် (ဥပမာ +0%%, +5%%, -5%%)",
    )
    parser.add_argument(
        "--bgm",
        type=Path,
        default=PROJECT_ROOT / "bgm.mp3",
        help="နောက်ခံတီးလုံး MP3 ဖိုင် (Default: bgm.mp3 - ရှိလျှင် အလိုအလျောက် ထည့်ပေးမည်)",
    )
    parser.add_argument(
        "--bgm-volume",
        type=float,
        default=DEFAULT_BGM_VOLUME,
        help=f"နောက်ခံတီးလုံး အသံအတိုးအကျယ် 0.0-1.0 (Default: {DEFAULT_BGM_VOLUME})",
    )
    parser.add_argument(
        "--watermark",
        type=str,
        default=None,
        help="အောက်ခြေ အနီရောင် Watermark စာသား (Default: MMNOVELCOMIC.COM)",
    )
    parser.add_argument(
        "--free-banner",
        action="store_true",
        help=f'အပေါ်နားမှာ "{DEFAULT_TOP_BANNER_TEXT}" စာတန်းထည့်ရန်',
    )
    parser.add_argument(
        "--font",
        type=Path,
        default=None,
        help="မြန်မာဖောင့် TTF/OTF ဖိုင်လမ်းကြောင်း (ဥပမာ fonts/NotoSansMyanmar-Bold.ttf)",
    )
    parser.add_argument(
        "--zoom",
        type=float,
        default=DEFAULT_ZOOM_STRENGTH,
        help=f"Ken Burns Zoom-in ပမာဏ (Default: {DEFAULT_ZOOM_STRENGTH})",
    )
    parser.add_argument(
        "--overlay-engine",
        choices=["auto", "playwright", "pillow"],
        default="auto",
        help="မြန်မာစာတန်းထိုး PNG ထုတ်မည့် engine (Default: auto)",
    )
    parser.add_argument(
        "--video-engine",
        choices=["auto", "moviepy", "ffmpeg"],
        default="auto",
        help="ဗီဒီယိုပေါင်းစပ်မည့် engine (Default: auto)",
    )
    parser.add_argument(
        "--from-script",
        type=Path,
        default=None,
        help="Gemini ထပ်မခေါ်ဘဲ ရှိပြီးသား script.json ဖိုင်မှ ဆက်လက်ထုတ်လုပ်ရန်",
    )
    parser.add_argument(
        "--skip-images",
        action="store_true",
        help="output/images/ ထဲတွင် ရှိပြီးသား ပုံ ၅ ပုံကို ပြန်သုံးရန်",
    )
    return parser.parse_args()


def run_pipeline(args: argparse.Namespace) -> Path:
    started_at = time.perf_counter()

    config = PipelineConfig(
        input_file=args.input,
        final_video_path=args.output,
        bgm_path=args.bgm,
        bgm_volume=max(0.0, min(1.0, args.bgm_volume)),
        zoom_strength=max(0.0, min(0.5, args.zoom)),
        font_path=args.font,
        overlay_engine=args.overlay_engine,
        video_engine=args.video_engine,
    )
    if args.model:
        normalized = normalize_gemini_model(args.model)
        if args.no_model_fallback:
            config.gemini_models = [normalized]
        else:
            config.gemini_models = resolve_gemini_models(preferred_model=normalized)
        config.gemini_model = config.gemini_models[0]

    if args.tts_engine:
        config.tts_engine = args.tts_engine
    if args.voice:
        config.tts_voice = args.voice
    if args.nara_dir:
        config.nara_model_dir = args.nara_dir
    if args.nara_threads is not None:
        config.nara_threads = args.nara_threads
    if args.rate:
        config.tts_rate = args.rate
    if args.watermark:
        config.watermark_text = args.watermark
    if args.free_banner:
        config.top_banner_text = DEFAULT_TOP_BANNER_TEXT

    config.ensure_dirs()

    print("=" * 68)
    print("  Burmese Novel 9:16 Promo Video Automation Pipeline")
    print("=" * 68)

    # Step 1 & 2: Input + Gemini Structured Output (5 Scenes)
    if args.from_script:
        print(f"\n[1/5] Loading existing script JSON: {args.from_script}")
        script = load_promo_script(args.from_script)
    else:
        print("\n[1/5] Loading Burmese Synopsis & Chapter 1...")
        novel_input = load_novel_input(
            input_file=config.input_file,
            interactive=args.interactive,
        )
        print(
            f"  Loaded synopsis ({len(novel_input.synopsis)} chars) & "
            f"chapter_1 ({len(novel_input.chapter_1)} chars)."
        )

        print(
            f"\n[2/5] Generating 5-scene script & Anime/Manhwa prompts via Gemini "
            f"({' -> '.join(config.gemini_models)})..."
        )
        script = generate_promo_script(
            novel=novel_input,
            api_key=config.gemini_api_key,
            models=config.gemini_models,
            save_path=config.script_json_path,
        )
        print(f"  Title: {script.title}")
        print(f"  Saved structured script -> {config.script_json_path}")

    for sc in script.scenes:
        print(f"    Scene {sc.scene_number}: {sc.burmese_narration}")

    # Step 3: Download 5 vertical images from Pollinations.ai
    print("\n[3/5] Generating 9:16 (1080x1920) Anime/Manhwa images via Pollinations.ai...")
    if args.skip_images:
        image_paths = [config.images_dir / f"scene_{sc.scene_number}.jpg" for sc in script.scenes]
        missing = [p for p in image_paths if not p.is_file()]
        if missing:
            raise FileNotFoundError(f"--skip-images enabled, but missing files: {missing}")
        print("  Reusing existing images from output/images/.")
    else:
        image_paths = generate_all_scene_images(
            scenes=script.scenes,
            output_dir=config.images_dir,
            width=config.width,
            height=config.height,
        )

    # Step 4: Burmese TTS (Nara Mini v1 default / optional edge-tts) + exact duration measurement
    print(f"\n[4/5] Generating Burmese TTS audio (engine={config.tts_engine}, voice={config.tts_voice})...")
    audio_items = generate_all_scene_audio(
        scenes=script.scenes,
        output_dir=config.audio_dir,
        voice=config.tts_voice,
        rate=config.tts_rate,
        engine=config.tts_engine,
        nara_model_dir=config.nara_model_dir,
        nara_threads=config.nara_threads,
    )

    # Step 5: Transparent PNG Burmese subtitles + Red Watermark
    print("\n[5/5] Rendering transparent 1080x1920 Burmese subtitle + watermark PNGs & composing video...")
    overlay_paths = render_all_overlays(
        scenes=script.scenes,
        output_dir=config.overlays_dir,
        watermark_text=config.watermark_text,
        fonts_dir=config.fonts_dir,
        explicit_font=config.font_path,
        engine=config.overlay_engine,
        width=config.width,
        height=config.height,
        top_banner_text=config.top_banner_text,
    )

    # Step 6: Ken Burns Zoom + Overlay + TTS + Optional BGM -> output_promo.mp4
    assets = [
        SceneAsset(
            scene_number=sc.scene_number,
            image_path=img_path,
            overlay_path=ov_path,
            audio_path=aud.audio_path,
            duration=aud.duration,
        )
        for sc, img_path, ov_path, aud in zip(script.scenes, image_paths, overlay_paths, audio_items)
    ]

    bgm_file = config.bgm_path if config.bgm_path.is_file() else None
    if bgm_file:
        print(f"  Found background music: {bgm_file}")
    else:
        print("  No custom bgm.mp3 found — auto-generating cinematic ambient BGM...")
        bgm_file = ensure_default_bgm(config.output_dir)
        print(f"  Auto BGM ready -> {bgm_file}")

    final_video = compose_promo_video(
        assets=assets,
        output_path=config.final_video_path,
        bgm_path=bgm_file,
        bgm_volume=config.bgm_volume,
        width=config.width,
        height=config.height,
        fps=config.fps,
        zoom_strength=config.zoom_strength,
        engine=config.video_engine,
    )

    elapsed = time.perf_counter() - started_at
    total_video_sec = sum(a.duration for a in audio_items)
    print("\n" + "=" * 68)
    print(f"  SUCCESS! Promo video saved to: {final_video}")
    print(f"  Duration: ~{total_video_sec:.2f}s | Resolution: {config.width}x{config.height} | 30fps H.264")
    print(f"  Completed in {elapsed:.1f}s")
    print("=" * 68)
    return final_video


def main() -> None:
    _configure_console_utf8()
    args = parse_args()
    try:
        run_pipeline(args)
    except KeyboardInterrupt:
        print("\nလုပ်ငန်းစဉ်ကို အသုံးပြုသူမှ ရပ်တန့်လိုက်ပါသည်။")
        sys.exit(130)
    except Exception as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
