"""Generate a royalty-free, cinematic dark-fantasy ambient BGM track automatically.

Uses pure Python/NumPy synthesis (+ optional FFmpeg MP3 encoding) so no external
downloads, copyright issues, or manual user uploads are required.
"""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44_100


def _ensure_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _synthesize_cinematic_pad(duration_sec: float = 55.0, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a warm, suspenseful anime/webnovel minor-key ambient pad (stereo float32)."""
    n_samples = int(duration_sec * sample_rate)
    t = np.linspace(0.0, duration_sec, n_samples, endpoint=False, dtype=np.float32)

    # Emotional cinematic chord progression: Dm -> Bb -> F -> C (each bar 6.875s, repeats smoothly)
    chords_hz = [
        (146.83, 174.61, 220.00, 293.66),  # D minor
        (116.54, 146.83, 174.61, 233.08),  # Bb major
        (174.61, 220.00, 261.63, 349.23),  # F major
        (130.81, 164.81, 196.00, 261.63),  # C major
    ]
    bar_len = 6.875
    n_chords = len(chords_hz)

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)

    # Smooth crossfaded chord pad layers
    num_bars = int(np.ceil(duration_sec / bar_len)) + 1
    for bar_idx in range(num_bars):
        chord = chords_hz[bar_idx % n_chords]
        bar_start = bar_idx * bar_len
        start_i = int(bar_start * sample_rate)
        end_i = min(n_samples, int((bar_start + bar_len + 1.8) * sample_rate))
        if start_i >= n_samples or end_i <= start_i:
            continue

        seg_t = t[start_i:end_i] - bar_start
        seg_len = seg_t[-1] - seg_t[0] + (1.0 / sample_rate)

        # Soft attack & release envelope for seamless transitions
        attack = np.clip(seg_t / 1.4, 0.0, 1.0)
        release = np.clip((seg_len - seg_t) / 1.8, 0.0, 1.0)
        env = (attack * release).astype(np.float32)

        # Subtle slow breathing LFO
        lfo = 0.86 + 0.14 * np.sin(2.0 * np.pi * 0.18 * t[start_i:end_i])

        # Warm detuned sine + soft 2nd harmonic
        bar_l = np.zeros_like(seg_t)
        bar_r = np.zeros_like(seg_t)
        for note_idx, freq in enumerate(chord):
            detune = 1.0 + (0.0028 if note_idx % 2 == 0 else -0.0028)
            weight = 0.34 if note_idx == 0 else 0.20
            bar_l += weight * (
                np.sin(2.0 * np.pi * freq * seg_t)
                + 0.18 * np.sin(2.0 * np.pi * freq * 2.0 * seg_t)
            )
            bar_r += weight * (
                np.sin(2.0 * np.pi * freq * detune * seg_t + 0.4)
                + 0.18 * np.sin(2.0 * np.pi * freq * 2.0 * detune * seg_t + 0.2)
            )

        # Gentle sub-bass root pulse (very subtle dramatic heartbeat)
        root_hz = chord[0] * 0.5
        pulse = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.5 * seg_t)
        sub = 0.24 * np.sin(2.0 * np.pi * root_hz * seg_t) * pulse

        left[start_i:end_i] += (bar_l * lfo + sub) * env
        right[start_i:end_i] += (bar_r * lfo + sub) * env

    # Delicate sparse high piano-like shimmer arpeggio
    arp_notes = [587.33, 523.25, 440.00, 349.23, 523.25, 659.25, 440.00, 392.00]
    step_sec = bar_len / 4.0
    n_steps = int(duration_sec / step_sec)
    for step in range(n_steps):
        s_start = step * step_sec + 0.15
        s_i = int(s_start * sample_rate)
        s_end = min(n_samples, int((s_start + 2.4) * sample_rate))
        if s_i >= n_samples or s_end <= s_i:
            continue
        st = t[s_i:s_end] - s_start
        note_hz = arp_notes[step % len(arp_notes)]
        decay = np.exp(-st * 2.1).astype(np.float32) * np.clip(st / 0.03, 0.0, 1.0)
        tone = 0.08 * np.sin(2.0 * np.pi * note_hz * st) * decay
        if step % 2 == 0:
            left[s_i:s_end] += tone
            right[s_i:s_end] += tone * 0.55
        else:
            left[s_i:s_end] += tone * 0.55
            right[s_i:s_end] += tone

    # Normalize cleanly to -3 dBFS peak (video_composer scales down further to bgm_volume)
    stereo = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(stereo))) or 1.0
    stereo = (stereo / peak) * 0.70

    # Gentle overall fade-in (1.0s) and fade-out (2.0s)
    fade_in_n = min(n_samples // 4, int(1.0 * sample_rate))
    fade_out_n = min(n_samples // 4, int(2.0 * sample_rate))
    if fade_in_n > 0:
        stereo[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)[:, None]
    if fade_out_n > 0:
        stereo[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n, dtype=np.float32)[:, None]

    return stereo


def _write_wav(path: Path, stereo: np.ndarray, sample_rate: int = SAMPLE_RATE) -> Path:
    pcm16 = np.clip(stereo * 32767.0, -32768.0, 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return path


def ensure_default_bgm(output_dir: Path, duration_sec: float = 55.0) -> Path:
    """Return a cached auto-generated cinematic BGM file (MP3 if FFmpeg is available, else WAV)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    mp3_path = output_dir / "auto_bgm.mp3"
    wav_path = output_dir / "auto_bgm.wav"

    if mp3_path.is_file() and mp3_path.stat().st_size > 10_000:
        return mp3_path
    if wav_path.is_file() and wav_path.stat().st_size > 10_000:
        return wav_path

    stereo = _synthesize_cinematic_pad(duration_sec=duration_sec, sample_rate=SAMPLE_RATE)
    _write_wav(wav_path, stereo, sample_rate=SAMPLE_RATE)

    ffmpeg = _ensure_ffmpeg()
    if ffmpeg:
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(wav_path),
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "128k",
                    str(mp3_path),
                ],
                check=True,
                capture_output=True,
            )
            if mp3_path.is_file() and mp3_path.stat().st_size > 10_000:
                try:
                    wav_path.unlink()
                except OSError:
                    pass
                return mp3_path
        except Exception:
            pass

    return wav_path
