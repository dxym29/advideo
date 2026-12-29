"""Generate Burmese narration MP3 audio files using edge-tts and measure exact durations."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.config import DEFAULT_TTS_RATE, DEFAULT_TTS_VOICE
from src.script_generator import Scene


@dataclass
class SceneAudio:
    """Generated audio file metadata for a single scene."""

    scene_number: int
    audio_path: Path
    duration: float


def measure_audio_duration(audio_path: Path) -> float:
    """Measure exact MP3 audio duration in seconds using ffprobe, mutagen, or moviepy."""
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # 1. ffprobe (most accurate for MP3 frame durations)
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            result = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(audio_path),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            value = float(result.stdout.strip())
            if value > 0:
                return value
        except Exception:
            pass

    # 2. mutagen
    try:
        from mutagen.mp3 import MP3

        info = MP3(str(audio_path)).info
        if info.length > 0:
            return float(info.length)
    except Exception:
        pass

    # 3. moviepy fallback
    try:
        try:
            from moviepy import AudioFileClip
        except ImportError:
            from moviepy.editor import AudioFileClip  # type: ignore

        with AudioFileClip(str(audio_path)) as clip:
            if clip.duration and clip.duration > 0:
                return float(clip.duration)
    except Exception:
        pass

    raise RuntimeError(
        f"Could not determine duration of {audio_path}. Ensure ffprobe, mutagen, or moviepy is installed."
    )


async def _synthesize_one(
    text: str,
    output_path: Path,
    voice: str,
    rate: str,
    max_retries: int = 3,
) -> None:
    """Synthesize a single narration clip via edge-tts with retries."""
    import edge_tts

    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await communicate.save(str(output_path))
            if output_path.is_file() and output_path.stat().st_size > 500:
                return
            raise RuntimeError("Generated MP3 file is empty or too small.")
        except Exception as exc:
            last_error = exc
            if attempt < max_retries:
                await asyncio.sleep(2 * attempt)

    raise RuntimeError(f"edge-tts failed after {max_retries} attempts: {last_error}")


async def _generate_all_async(
    scenes: list[Scene],
    output_dir: Path,
    voice: str,
    rate: str,
) -> list[SceneAudio]:
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[SceneAudio] = []

    for scene in scenes:
        mp3_path = output_dir / f"scene_{scene.scene_number}.mp3"
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Generating Burmese TTS ({voice})...")
        await _synthesize_one(scene.burmese_narration, mp3_path, voice=voice, rate=rate)
        duration = measure_audio_duration(mp3_path)
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Saved -> {mp3_path} ({duration:.2f}s)")
        results.append(
            SceneAudio(
                scene_number=scene.scene_number,
                audio_path=mp3_path,
                duration=duration,
            )
        )

    return results


def generate_all_scene_audio(
    scenes: list[Scene],
    output_dir: Path,
    voice: str = DEFAULT_TTS_VOICE,
    rate: str = DEFAULT_TTS_RATE,
) -> list[SceneAudio]:
    """Generate Burmese TTS MP3s for all scenes and return exact durations."""
    results = asyncio.run(_generate_all_async(scenes, output_dir, voice=voice, rate=rate))
    total_duration = sum(item.duration for item in results)
    print(f"  Total narration duration across {len(results)} scenes: {total_duration:.2f}s")
    return results
