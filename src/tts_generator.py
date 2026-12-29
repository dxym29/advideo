"""Generate Burmese narration audio using Nara Mini v1 (local ONNX) or optional edge-tts,
and measure exact audio durations.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

from src.config import (
    AVAILABLE_EDGE_VOICES,
    AVAILABLE_NARA_VOICES,
    DEFAULT_EDGE_VOICE,
    DEFAULT_NARA_VOICE,
    DEFAULT_TTS_ENGINE,
    DEFAULT_TTS_RATE,
    NARA_HF_REPO_ID,
    PROJECT_ROOT,
    normalize_nara_voice,
)
from src.script_generator import Scene


@dataclass
class SceneAudio:
    """Generated audio file metadata for a single scene."""

    scene_number: int
    audio_path: Path
    duration: float


def measure_audio_duration(audio_path: Path) -> float:
    """Measure exact WAV/MP3 audio duration in seconds."""
    if not audio_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # 1. Exact sample-accurate duration for WAV via Python stdlib
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if frames > 0 and rate > 0:
                    return float(frames) / float(rate)
        except Exception:
            pass

    # 2. ffprobe (accurate for both MP3 and WAV)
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

    # 3. mutagen (MP3)
    try:
        from mutagen.mp3 import MP3

        info = MP3(str(audio_path)).info
        if info.length > 0:
            return float(info.length)
    except Exception:
        pass

    # 4. moviepy fallback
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


def ensure_nara_model_downloaded(nara_dir: Path, repo_id: str = NARA_HF_REPO_ID) -> Path:
    """Ensure the YeeNyunn/nara-mini-v1 repository is downloaded locally."""
    synth_script = nara_dir / "synthesize.py"
    if synth_script.is_file():
        return nara_dir

    # Also check if user downloaded nara-mini-v1 in project root
    alt_dir = PROJECT_ROOT / "nara-mini-v1"
    if (alt_dir / "synthesize.py").is_file():
        return alt_dir

    print(f"  Local Nara Mini v1 not found at '{nara_dir}'. Downloading {repo_id} from Hugging Face...")
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError(
            "huggingface_hub မရှိသေးပါ။ `pip install huggingface_hub` သို့မဟုတ်\n"
            f"`hf download {repo_id} --local-dir {nara_dir}` ကို run ပေးပါ။"
        ) from exc

    nara_dir.mkdir(parents=True, exist_ok=True)
    # Skip full-precision PyTorch training weights if ONNX inference files are present to save bandwidth
    snapshot_download(
        repo_id=repo_id,
        local_dir=str(nara_dir),
        ignore_patterns=["weights/*", "weights/**"],
    )

    if not synth_script.is_file():
        raise FileNotFoundError(
            f"Downloaded {repo_id} to {nara_dir}, but synthesize.py was not found."
        )
    return nara_dir


def build_nara_command(
    nara_dir: Path,
    text: str,
    output_wav: Path,
    voice: str = DEFAULT_NARA_VOICE,
    threads: int | None = None,
    python_exe: str | None = None,
) -> list[str]:
    """Build the subprocess command invoking Nara Mini v1's synthesize.py."""
    norm_voice = normalize_nara_voice(voice)
    if norm_voice not in AVAILABLE_NARA_VOICES:
        raise ValueError(
            f"Invalid Nara Mini v1 voice '{voice}'. Available voices: {', '.join(AVAILABLE_NARA_VOICES)}"
        )

    cmd = [
        python_exe or sys.executable,
        str(nara_dir / "synthesize.py"),
        "--voice",
        norm_voice,
        "--text",
        text,
        "--output",
        str(output_wav.resolve()),
    ]
    if threads is not None and threads > 0:
        cmd.extend(["--threads", str(threads)])
    return cmd


def _synthesize_nara_scene(
    nara_dir: Path,
    text: str,
    output_wav: Path,
    voice: str,
    threads: int | None = None,
) -> None:
    """Run Nara Mini v1 local ONNX synthesis for a single scene."""
    cmd = build_nara_command(
        nara_dir=nara_dir,
        text=text,
        output_wav=output_wav,
        voice=voice,
        threads=threads,
    )
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    result = subprocess.run(
        cmd,
        cwd=str(nara_dir),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        stderr_tail = (result.stderr or result.stdout or "").strip()[-1500:]
        raise RuntimeError(
            f"Nara Mini v1 synthesis failed (exit {result.returncode}).\n"
            f"Tip: run `pip install -r {nara_dir / 'requirements.txt'}` if dependencies are missing.\n"
            f"Details:\n{stderr_tail}"
        )
    if not output_wav.is_file() or output_wav.stat().st_size < 1000:
        raise RuntimeError(f"Nara Mini v1 did not produce a valid WAV file at {output_wav}")


def _generate_all_nara(
    scenes: list[Scene],
    output_dir: Path,
    voice: str,
    nara_model_dir: Path,
    threads: int | None = None,
) -> list[SceneAudio]:
    """Generate 24kHz WAV audio clips for all scenes using Nara Mini v1."""
    norm_voice = normalize_nara_voice(voice)
    if norm_voice not in AVAILABLE_NARA_VOICES:
        print(
            f"  Voice '{voice}' is not a Nara Mini v1 voice; defaulting to '{DEFAULT_NARA_VOICE}'."
        )
        norm_voice = DEFAULT_NARA_VOICE

    resolved_dir = ensure_nara_model_downloaded(nara_model_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[SceneAudio] = []

    for scene in scenes:
        wav_path = output_dir / f"scene_{scene.scene_number}.wav"
        print(
            f"  [Scene {scene.scene_number}/{len(scenes)}] Generating Burmese TTS via Nara Mini v1 "
            f"(voice={norm_voice})..."
        )
        _synthesize_nara_scene(
            nara_dir=resolved_dir,
            text=scene.burmese_narration,
            output_wav=wav_path,
            voice=norm_voice,
            threads=threads,
        )
        duration = measure_audio_duration(wav_path)
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Saved -> {wav_path} ({duration:.2f}s)")
        results.append(
            SceneAudio(
                scene_number=scene.scene_number,
                audio_path=wav_path,
                duration=duration,
            )
        )

    return results


async def _synthesize_edge_one(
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


async def _generate_all_edge_async(
    scenes: list[Scene],
    output_dir: Path,
    voice: str,
    rate: str,
) -> list[SceneAudio]:
    if voice not in AVAILABLE_EDGE_VOICES:
        print(f"  Voice '{voice}' is not an edge-tts voice; defaulting to '{DEFAULT_EDGE_VOICE}'.")
        voice = DEFAULT_EDGE_VOICE

    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[SceneAudio] = []

    for scene in scenes:
        mp3_path = output_dir / f"scene_{scene.scene_number}.mp3"
        print(f"  [Scene {scene.scene_number}/{len(scenes)}] Generating Burmese TTS via edge-tts ({voice})...")
        await _synthesize_edge_one(scene.burmese_narration, mp3_path, voice=voice, rate=rate)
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
    voice: str = DEFAULT_NARA_VOICE,
    rate: str = DEFAULT_TTS_RATE,
    engine: str = DEFAULT_TTS_ENGINE,
    nara_model_dir: Path | None = None,
    nara_threads: int | None = None,
) -> list[SceneAudio]:
    """Generate Burmese TTS audio files for all scenes and return exact durations."""
    chosen = engine.strip().lower()
    if chosen == "nara":
        results = _generate_all_nara(
            scenes=scenes,
            output_dir=output_dir,
            voice=voice,
            nara_model_dir=nara_model_dir or (PROJECT_ROOT / "models" / "nara-mini-v1"),
            threads=nara_threads,
        )
    elif chosen == "edge":
        results = asyncio.run(_generate_all_edge_async(scenes, output_dir, voice=voice, rate=rate))
    else:
        raise ValueError(f"Unsupported TTS engine '{engine}'. Choose 'nara' or 'edge'.")

    total_duration = sum(item.duration for item in results)
    print(f"  Total narration duration across {len(results)} scenes: {total_duration:.2f}s")
    return results
