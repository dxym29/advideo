"""Compose the final 1080x1920 30fps H.264 promo video with Ken Burns zoom, overlays, TTS, and BGM.

Supports both MoviePy (v2 and v1 compatible) and direct FFmpeg composition.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from src.config import DEFAULT_BGM_VOLUME, DEFAULT_ZOOM_STRENGTH, VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH


@dataclass
class SceneAsset:
    """All media assets needed to compose a single video scene."""

    scene_number: int
    image_path: Path
    overlay_path: Path
    audio_path: Path
    duration: float


def _find_ffmpeg_executable() -> str | None:
    """Locate ffmpeg on PATH or via imageio-ffmpeg."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _compose_with_moviepy(
    assets: list[SceneAsset],
    output_path: Path,
    bgm_path: Path | None,
    bgm_volume: float,
    width: int,
    height: int,
    fps: int,
    zoom_strength: float,
) -> Path:
    """Compose video using MoviePy with sub-pixel smooth PIL Ken Burns zoom-in."""
    import numpy as np

    is_v2 = False
    try:
        from moviepy import (
            AudioFileClip,
            CompositeAudioClip,
            CompositeVideoClip,
            ImageClip,
            VideoClip,
            afx,
            concatenate_videoclips,
        )

        is_v2 = True
    except ImportError:
        from moviepy.editor import (  # type: ignore
            AudioFileClip,
            CompositeAudioClip,
            CompositeVideoClip,
            ImageClip,
            VideoClip,
            concatenate_videoclips,
        )
        from moviepy.audio.fx import all as afx  # type: ignore

    scene_clips = []
    open_resources = []

    try:
        for asset in assets:
            dur = max(0.5, float(asset.duration))
            with Image.open(asset.image_path) as raw_img:
                base_img = ImageOps.fit(
                    raw_img.convert("RGB"),
                    (width, height),
                    method=Image.Resampling.LANCZOS,
                )

            # Smooth sub-pixel centered Ken Burns zoom-in (1.0 -> 1.0 + zoom_strength)
            def make_zoom_frame(t: float, img: Image.Image = base_img, duration: float = dur):
                progress = min(1.0, max(0.0, t / duration))
                zoom = 1.0 + zoom_strength * progress
                crop_w = width / zoom
                crop_h = height / zoom
                left = (width - crop_w) * 0.5
                top = (height - crop_h) * 0.5
                frame_img = img.resize(
                    (width, height),
                    resample=Image.Resampling.BILINEAR,
                    box=(left, top, left + crop_w, top + crop_h),
                )
                return np.asarray(frame_img)

            bg_clip = VideoClip(make_zoom_frame, duration=dur)
            overlay_clip = ImageClip(str(asset.overlay_path))
            audio_clip = AudioFileClip(str(asset.audio_path))
            open_resources.append(audio_clip)

            if is_v2:
                overlay_clip = overlay_clip.with_duration(dur)
                composite = CompositeVideoClip([bg_clip, overlay_clip], size=(width, height)).with_duration(dur)
                composite = composite.with_audio(audio_clip)
            else:
                overlay_clip = overlay_clip.set_duration(dur)
                composite = CompositeVideoClip([bg_clip, overlay_clip], size=(width, height)).set_duration(dur)
                composite = composite.set_audio(audio_clip)

            scene_clips.append(composite)

        final_video = concatenate_videoclips(scene_clips, method="compose")
        total_duration = float(final_video.duration)

        if bgm_path and bgm_path.is_file():
            print(f"  Mixing background music ({bgm_path.name}, volume={bgm_volume:.2f})...")
            bgm_clip = AudioFileClip(str(bgm_path))
            open_resources.append(bgm_clip)

            fade_out = min(1.5, total_duration * 0.25)
            if is_v2:
                bgm_effects = [
                    afx.AudioLoop(duration=total_duration),
                    afx.MultiplyVolume(bgm_volume),
                    afx.AudioFadeOut(fade_out),
                ]
                bgm_mixed = bgm_clip.with_effects(bgm_effects)
                mixed_audio = CompositeAudioClip([final_video.audio, bgm_mixed])
                final_video = final_video.with_audio(mixed_audio)
            else:
                bgm_looped = afx.audio_loop(bgm_clip, duration=total_duration)
                bgm_mixed = bgm_looped.volumex(bgm_volume).audio_fadeout(fade_out)
                mixed_audio = CompositeAudioClip([final_video.audio, bgm_mixed])
                final_video = final_video.set_audio(mixed_audio)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_video.write_videofile(
            str(output_path),
            fps=fps,
            codec="libx264",
            audio_codec="aac",
            audio_bitrate="192k",
            preset="medium",
            ffmpeg_params=["-pix_fmt", "yuv420p", "-movflags", "+faststart"],
        )
        final_video.close()
        return output_path
    finally:
        for clip in scene_clips:
            try:
                clip.close()
            except Exception:
                pass
        for res in open_resources:
            try:
                res.close()
            except Exception:
                pass


def _compose_with_ffmpeg(
    assets: list[SceneAsset],
    output_path: Path,
    bgm_path: Path | None,
    bgm_volume: float,
    width: int,
    height: int,
    fps: int,
    zoom_strength: float,
) -> Path:
    """Compose video directly with FFmpeg (fast Ken Burns zoompan + PNG overlay + audio + BGM)."""
    ffmpeg = _find_ffmpeg_executable()
    if not ffmpeg:
        raise RuntimeError("FFmpeg executable မတွေ့ပါ။ FFmpeg သို့မဟုတ် MoviePy ကို install လုပ်ပေးပါ။")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd: list[str] = [ffmpeg, "-y"]
    filter_parts: list[str] = []
    concat_inputs: list[str] = []

    upscale_w = width * 2
    upscale_h = height * 2
    total_duration = 0.0

    # Input stream layout: for each scene i -> (3*i = image, 3*i+1 = overlay PNG, 3*i+2 = MP3 audio)
    for idx, asset in enumerate(assets):
        dur = max(0.5, float(asset.duration))
        n_frames = max(1, round(dur * fps))
        exact_dur = n_frames / fps
        total_duration += exact_dur

        cmd.extend(["-i", str(asset.image_path)])
        cmd.extend(["-i", str(asset.overlay_path)])
        cmd.extend(["-i", str(asset.audio_path)])

        img_idx = idx * 3
        ov_idx = idx * 3 + 1
        aud_idx = idx * 3 + 2

        # Smooth centered Ken Burns zoom-in from 1.0 to 1.0 + zoom_strength
        denom = max(1, n_frames - 1)
        filter_parts.append(
            f"[{img_idx}:v]"
            f"scale={upscale_w}:{upscale_h}:force_original_aspect_ratio=increase,"
            f"crop={upscale_w}:{upscale_h},"
            f"zoompan=z='1+{zoom_strength:.4f}*(on/{denom})':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={n_frames}:s={width}x{height}:fps={fps},format=rgba[bg{idx}]"
        )
        filter_parts.append(
            f"[{ov_idx}:v]scale={width}:{height},format=rgba[ov{idx}]"
        )
        filter_parts.append(
            f"[bg{idx}][ov{idx}]overlay=0:0:format=auto,format=yuv420p,setsar=1[v{idx}]"
        )
        filter_parts.append(
            f"[{aud_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad,atrim=0:{exact_dur:.6f},asetpts=PTS-STARTPTS[a{idx}]"
        )
        concat_inputs.append(f"[v{idx}][a{idx}]")

    n_scenes = len(assets)
    filter_parts.append(f"{''.join(concat_inputs)}concat=n={n_scenes}:v=1:a=1[vout][voice]")

    has_bgm = bool(bgm_path and bgm_path.is_file())
    if has_bgm and bgm_path is not None:
        print(f"  Mixing background music ({bgm_path.name}, volume={bgm_volume:.2f})...")
        bgm_idx = n_scenes * 3
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        fade_dur = min(1.5, total_duration * 0.25)
        fade_start = max(0.0, total_duration - fade_dur)
        filter_parts.append(
            f"[{bgm_idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=0:{total_duration:.6f},asetpts=PTS-STARTPTS,"
            f"volume={bgm_volume:.3f},"
            f"afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm]"
        )
        filter_parts.append(
            "[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
        audio_map = "[aout]"
    else:
        audio_map = "[voice]"

    filter_complex = ";".join(filter_parts)
    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            audio_map,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-r",
            str(fps),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg video export failed:\n{result.stderr[-2000:]}")

    return output_path


def compose_promo_video(
    assets: list[SceneAsset],
    output_path: Path,
    bgm_path: Path | None = None,
    bgm_volume: float = DEFAULT_BGM_VOLUME,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    fps: int = VIDEO_FPS,
    zoom_strength: float = DEFAULT_ZOOM_STRENGTH,
    engine: str = "auto",
) -> Path:
    """Compose all 5 scenes into the final 9:16 H.264 30fps MP4 promo video."""
    if not assets:
        raise ValueError("No scene assets provided for video composition.")

    chosen = engine.lower()
    has_moviepy = importlib.util.find_spec("moviepy") is not None
    has_ffmpeg = _find_ffmpeg_executable() is not None

    if chosen == "auto":
        if has_moviepy:
            chosen = "moviepy"
        elif has_ffmpeg:
            chosen = "ffmpeg"
        else:
            raise RuntimeError("MoviePy သို့မဟုတ် FFmpeg ကို install လုပ်ထားရန် လိုအပ်ပါသည်။")

    print(f"  Exporting final video using engine='{chosen}' ({width}x{height} @ {fps}fps, H.264)...")
    if chosen == "moviepy":
        return _compose_with_moviepy(
            assets=assets,
            output_path=output_path,
            bgm_path=bgm_path,
            bgm_volume=bgm_volume,
            width=width,
            height=height,
            fps=fps,
            zoom_strength=zoom_strength,
        )
    if chosen == "ffmpeg":
        return _compose_with_ffmpeg(
            assets=assets,
            output_path=output_path,
            bgm_path=bgm_path,
            bgm_volume=bgm_volume,
            width=width,
            height=height,
            fps=fps,
            zoom_strength=zoom_strength,
        )

    raise ValueError(f"Unsupported video engine: {engine}. Choose 'auto', 'moviepy', or 'ffmpeg'.")
