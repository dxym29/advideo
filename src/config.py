"""Central configuration and path management for the Promo Video Generator."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Optional fallback: load .env WITHOUT overriding existing Windows/OS environment variables
load_dotenv(PROJECT_ROOT / ".env", override=False)

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30
SCENE_COUNT = 5

AVAILABLE_GEMINI_MODELS = (
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
)
GEMINI_MODEL_ALIASES: dict[str, str] = {
    "3.6-flash": "gemini-3.6-flash",
    "3.6 flash": "gemini-3.6-flash",
    "gemini-3.6-flash": "gemini-3.6-flash",
    "3.8-flash": "gemini-3.8-flash",
    "3.8 flash": "gemini-3.8-flash",
    "gemini-3.8-flash": "gemini-3.8-flash",
    "3.1-flash-lite": "gemini-3.1-flash-lite",
    "3.1-flashlite": "gemini-3.1-flash-lite",
    "3.1 flash lite": "gemini-3.1-flash-lite",
    "3.1 flashlite": "gemini-3.1-flash-lite",
    "gemini-3.1-flash-lite": "gemini-3.1-flash-lite",
    "3.5-flash-lite": "gemini-3.5-flash-lite",
    "3.5-flashlite": "gemini-3.5-flash-lite",
    "3.5 flash lite": "gemini-3.5-flash-lite",
    "3.5 flashlite": "gemini-3.5-flash-lite",
    "gemini-3.5-flash-lite": "gemini-3.5-flash-lite",
}
DEFAULT_GEMINI_MODEL = AVAILABLE_GEMINI_MODELS[0]

DEFAULT_TTS_ENGINE = "nara"  # "nara" (YeeNyunn/nara-mini-v1 local ONNX) | "edge" (edge-tts)
NARA_HF_REPO_ID = "YeeNyunn/nara-mini-v1"
AVAILABLE_NARA_VOICES = ("shoon", "thazin", "ko-banyar", "htet-myat")
NARA_VOICE_ALIASES: dict[str, str] = {
    "shoon": "shoon",
    "thazin": "thazin",
    "ko-banyar": "ko-banyar",
    "ko banyar": "ko-banyar",
    "kobanyar": "ko-banyar",
    "htet-myat": "htet-myat",
    "htet myat": "htet-myat",
    "htetmyat": "htet-myat",
}
DEFAULT_NARA_VOICE = "shoon"

AVAILABLE_EDGE_VOICES = ("my-MM-ThihaNeural", "my-MM-NilarNeural")
DEFAULT_EDGE_VOICE = "my-MM-ThihaNeural"
AVAILABLE_TTS_VOICES = AVAILABLE_NARA_VOICES + AVAILABLE_EDGE_VOICES
DEFAULT_TTS_VOICE = DEFAULT_NARA_VOICE
DEFAULT_TTS_RATE = "+0%"
DEFAULT_WATERMARK_TEXT = "MMNOVELCOMIC.COM"
DEFAULT_TOP_BANNER_TEXT = "အခမဲ့ အစအဆုံး ဖတ်လို့ရပါပြီ"
DEFAULT_BGM_VOLUME = 0.14
DEFAULT_ZOOM_STRENGTH = 0.10  # 1.00x -> 1.10x gentle Ken Burns zoom-in

POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"


def normalize_nara_voice(voice_name: str) -> str:
    """Normalize Nara Mini v1 voice aliases (e.g. 'ko banyar' -> 'ko-banyar')."""
    cleaned = voice_name.strip()
    return NARA_VOICE_ALIASES.get(cleaned.lower(), cleaned)


def normalize_gemini_model(model_name: str) -> str:
    """Normalize shorthand model names (e.g. '3.8-flash', '3.5 flashlite') to full Gemini API IDs."""
    cleaned = model_name.strip()
    return GEMINI_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def resolve_gemini_api_key() -> str:
    """Read Gemini API key from Windows/OS environment variables first (GEMINI_API_KEY / GOOGLE_API_KEY)."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val and val.lower() != "your_gemini_api_key_here":
            return val
    return ""


def resolve_gemini_models(preferred_model: str | None = None) -> list[str]:
    """Build ordered Gemini model list with automatic fallback across the configured Flash/Flash-Lite models."""
    ordered: list[str] = []

    if preferred_model:
        ordered.append(normalize_gemini_model(preferred_model))

    env_models = os.environ.get("GEMINI_MODELS", "").strip()
    if env_models:
        for item in env_models.split(","):
            if item.strip():
                ordered.append(normalize_gemini_model(item))

    env_single = os.environ.get("GEMINI_MODEL", "").strip()
    if env_single:
        ordered.append(normalize_gemini_model(env_single))

    for default_m in AVAILABLE_GEMINI_MODELS:
        ordered.append(default_m)

    # Deduplicate while preserving priority order
    seen: set[str] = set()
    unique: list[str] = []
    for m in ordered:
        if m not in seen:
            seen.add(m)
            unique.append(m)
    return unique


@dataclass
class PipelineConfig:
    """Runtime configuration for a video generation run."""

    input_file: Path = PROJECT_ROOT / "input.txt"
    output_dir: Path = PROJECT_ROOT / "output"
    final_video_path: Path = PROJECT_ROOT / "output_promo.mp4"
    bgm_path: Path = PROJECT_ROOT / "bgm.mp3"
    fonts_dir: Path = PROJECT_ROOT / "fonts"

    gemini_api_key: str = field(default_factory=resolve_gemini_api_key)
    gemini_model: str = field(default_factory=lambda: resolve_gemini_models()[0])
    gemini_models: list[str] = field(default_factory=resolve_gemini_models)

    tts_engine: str = field(default_factory=lambda: os.getenv("TTS_ENGINE", DEFAULT_TTS_ENGINE).strip().lower())
    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", DEFAULT_TTS_VOICE).strip())
    tts_rate: str = field(default_factory=lambda: os.getenv("TTS_RATE", DEFAULT_TTS_RATE).strip())
    nara_model_dir: Path = field(
        default_factory=lambda: Path(os.getenv("NARA_MODEL_DIR", str(PROJECT_ROOT / "models" / "nara-mini-v1")))
    )
    nara_threads: int | None = None

    watermark_text: str = field(
        default_factory=lambda: os.getenv("WATERMARK_TEXT", DEFAULT_WATERMARK_TEXT).strip()
    )
    top_banner_text: str = ""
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
