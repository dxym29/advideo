"""Download 9:16 Anime/Manhwa fantasy scene images using Pollinations.ai free API."""

from __future__ import annotations

import io
import time
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageOps

from src.config import POLLINATIONS_BASE_URL, VIDEO_HEIGHT, VIDEO_WIDTH
from src.script_generator import Scene

USER_AGENT = "BurmeseNovelPromoGenerator/1.0 (+https://github.com/dxym29/advideo)"


def build_pollinations_url(
    prompt: str,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    model: str = "flux",
) -> str:
    """Construct the exact Pollinations.ai free image generation URL."""
    encoded_prompt = quote(prompt.strip(), safe="")
    return f"{POLLINATIONS_BASE_URL}/{encoded_prompt}?width={width}&height={height}&model={model}&nologo=true"


def _normalize_image_bytes(
    image_bytes: bytes,
    target_width: int = VIDEO_WIDTH,
    target_height: int = VIDEO_HEIGHT,
) -> Image.Image:
    """Validate downloaded bytes as an image and ensure exact 1080x1920 RGB dimensions."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img.load()
        rgb = img.convert("RGB")
        if rgb.size != (target_width, target_height):
            rgb = ImageOps.fit(
                rgb,
                (target_width, target_height),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
        return rgb


def download_scene_image(
    scene: Scene,
    output_dir: Path,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    max_retries: int = 3,
    timeout: int = 120,
) -> Path:
    """Download a single 9:16 scene image from Pollinations.ai with retry logic."""
    output_dir.mkdir(parents=True, exist_ok=True)
    target_path = output_dir / f"scene_{scene.scene_number}.jpg"

    url = build_pollinations_url(scene.image_prompt, width=width, height=height, model="flux")
    last_error: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            response = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
            )
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" in content_type or len(response.content) < 5_000:
                raise ValueError(
                    f"Unexpected non-image response (Content-Type={content_type}, bytes={len(response.content)})"
                )

            normalized = _normalize_image_bytes(response.content, width, height)
            normalized.save(target_path, format="JPEG", quality=95)
            return target_path

        except Exception as exc:
            last_error = exc
            if attempt < max_retries:
                wait_seconds = 3 * attempt
                print(
                    f"  [Scene {scene.scene_number}] Image download failed (attempt {attempt}/{max_retries}): {exc}. "
                    f"Retrying in {wait_seconds}s..."
                )
                time.sleep(wait_seconds)

    raise RuntimeError(
        f"Failed to download image for Scene {scene.scene_number} from Pollinations.ai after "
        f"{max_retries} attempts: {last_error}"
    )


def generate_all_scene_images(
    scenes: list[Scene],
    output_dir: Path,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
) -> list[Path]:
    """Download all 5 scene images sequentially (polite to Pollinations free tier)."""
    image_paths: list[Path] = []
    for scene in scenes:
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Downloading 9:16 artwork from Pollinations.ai...")
        img_path = download_scene_image(scene, output_dir=output_dir, width=width, height=height)
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Saved -> {img_path}")
        image_paths.append(img_path)
    return image_paths
