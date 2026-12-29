"""Central configuration and path management for the Promo Video Generator."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load environment variables from .env if present
load_dotenv(PROJECT_ROOT / ".env")

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30
SCENE_COUNT = 5

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_TTS_VOICE = "my-MM-ThihaNeural"
AVAILABLE_TTS_VOICES = ("my-MM-ThihaNeural", "my-MM-NilarNeural")
DEFAULT_TTS_RATE = "+0%"
DEFAULT_WATERMARK_TEXT = "MMNOVELCOMIC.COM"
DEFAULT_BGM_VOLUME = 0.14
DEFAULT_ZOOM_STRENGTH = 0.10  # 1.00x -> 1.10x gentle Ken Burns zoom-in

POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"


@dataclass
class PipelineConfig:
    """Runtime configuration for a video generation run."""

    input_file: Path = PROJECT_ROOT / "input.txt"
    output_dir: Path = PROJECT_ROOT / "output"
    final_video_path: Path = PROJECT_ROOT / "output_promo.mp4"
    bgm_path: Path = PROJECT_ROOT / "bgm.mp3"
    fonts_dir: Path = PROJECT_ROOT / "fonts"

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip())

    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", DEFAULT_TTS_VOICE).strip())
    tts_rate: str = field(default_factory=lambda: os.getenv("TTS_RATE", DEFAULT_TTS_RATE).strip())

    watermark_text: str = field(
        default_factory=lambda: os.getenv("WATERMARK_TEXT", DEFAULT_WATERMARK_TEXT).strip()
    )
    font_path: Path | None = None

    width: int = VIDEO_WIDTH
    height: int = VIDEO_HEIGHT
    fps: int = VIDEO_FPS
    zoom_strength: float = DEFAULT_ZOOM_STRENGTH
    bgm_volume: float = DEFAULT_BGM_VOLUME

    overlay_engine: str = "auto"  # "auto" | "playwright" | "pillow"
    video_engine: str = "auto"    # "auto" | "moviepy" | "ffmpeg"

    @property
    def images_dir(self) -> Path:
        return self.output_dir / "images"

    @property
    def audio_dir(self) -> Path:
        return self.output_dir / "audio"

    @property
    def overlays_dir(self) -> Path:
        return self.output_dir / "overlays"

    @property
    def script_json_path(self) -> Path:
        return self.output_dir / "script.json"

    def ensure_dirs(self) -> None:
        """Create required output subdirectories."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.overlays_dir.mkdir(parents=True, exist_ok=True)
        self.final_video_path.parent.mkdir(parents=True, exist_ok=True)


def discover_myanmar_font(fonts_dir: Path | None = None, explicit_font: Path | None = None) -> Path | None:
    """Locate the best available Myanmar Unicode TrueType/OpenType font on this system."""
    if explicit_font and explicit_font.is_file():
        return explicit_font

    search_dirs: list[Path] = []
    if fonts_dir and fonts_dir.is_dir():
        search_dirs.append(fonts_dir)
    if (PROJECT_ROOT / "fonts").is_dir():
        search_dirs.append(PROJECT_ROOT / "fonts")

    # Common OS font directories
    search_dirs.extend(
        [
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
            Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts",
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    )

    preferred_names = [
        "NotoSansMyanmar-Bold.ttf",
        "NotoSansMyanmar-SemiBold.ttf",
        "NotoSansMyanmar-Regular.ttf",
        "Pyidaungsu-Bold.ttf",
        "Pyidaungsu-2.5.3_Bold.ttf",
        "Pyidaungsu-Regular.ttf",
        "Pyidaungsu-2.5.3_Regular.ttf",
        "Padauk-Bold.ttf",
        "mmrtextb.ttf",
        "mmrtext.ttf",
    ]

    # First check direct matches in preferred order
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for name in preferred_names:
            candidate = directory / name
            if candidate.is_file():
                return candidate

    # Recursive fallback for Linux/macOS nested font folders or custom font names
    myanmar_keywords = ("notosansmyanmar", "pyidaungsu", "padauk", "mmrtext", "myanmar")
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        try:
            for ext in ("*.ttf", "*.otf"):
                for font_file in directory.rglob(ext):
                    lower_name = font_file.name.lower()
                    if any(keyword in lower_name for keyword in myanmar_keywords):
                        return font_file
        except OSError:
            continue

    return None
