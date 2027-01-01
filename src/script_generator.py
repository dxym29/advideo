"""Generate 5-scene Burmese narration & Anime/Manhwa image prompts via Google Gemini."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from src.config import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    SCENE_COUNT,
    normalize_gemini_model,
    resolve_gemini_api_key,
)
from src.input_loader import NovelInput


class Scene(BaseModel):
    """Single promo video scene with Burmese narration and English image prompt."""

    scene_number: int = Field(
        ...,
        ge=1,
        le=SCENE_COUNT,
        description="Sequential scene number from 1 to 5.",
    )
    burmese_narration: str = Field(
        ...,
        min_length=5,
        description=(
            "Captivating spoken Burmese narration told in FIRST-PERSON protagonist POV "
            "(matching the protagonist's gender/tone, e.g. ကျွန်တော် / ကျွန်မ / ငါ), "
            "~9-11 seconds when spoken aloud. Plain Myanmar Unicode text only, no markdown, no emojis, no speaker labels."
        ),
    )
    image_prompt: str = Field(
        ...,
        min_length=15,
        description=(
            "Detailed English visual prompt in Anime/Manhwa Fantasy style for a vertical 9:16 portrait scene. "
            "Must contain NO text, NO letters, NO logos, NO speech bubbles, and NO watermarks."
        ),
    )


class PromoScript(BaseModel):
    """Structured 5-scene promo video script returned by Gemini."""

    title: str = Field(
        ...,
        min_length=1,
        description="The novel's actual book title in Burmese (စာအုပ် title, separate from hook_title).",
    )
    hook_title: str = Field(
        default="",
        description=(
            "A short, explosive, scroll-stopping Burmese hook title (6-14 words) derived from "
            "Synopsis and Chapter 1 to show on the 2-second intro card BEFORE Scene 1. "
            "Must be SEPARATE from the book title — focus on conflict, twist, or shock value."
        ),
    )
    scenes: list[Scene] = Field(
        ...,
        min_length=SCENE_COUNT,
        max_length=SCENE_COUNT,
        description="Exactly 5 sequential scenes (10 seconds each) forming a ~50-second viral webnovel recap ad.",
    )


SYSTEM_INSTRUCTION = """You are an expert Burmese webnovel promo scriptwriter and Anime/Manhwa visual art director.

Your task is to turn a Burmese novel's Synopsis and Chapter 1 into an irresistible 5-scene vertical 9:16 webnovel recap ad video script (for TikTok / Facebook Reels / YouTube Shorts) with a total spoken duration of approximately 50 seconds (5 scenes × ~10 seconds each).

CRITICAL TITLE & HOOK RULE:
- `title`: The novel's own book title (စာအုပ် title) in Burmese.
- `hook_title`: A SEPARATE, punchy, scroll-stopping Burmese hook headline (6–14 words, no emojis, no quotes) inspired by Synopsis & Chapter 1, shown during the 2-second book-cover intro BEFORE Scene 1 starts. Do NOT just repeat `title` here.

CRITICAL VOICE & PERSPECTIVE RULE:
- Write EVERY scene's `burmese_narration` strictly in **FIRST-PERSON PROTAGONIST POV** (ဇာတ်လိုက်ကိုယ်တိုင် ပြန်ပြောနေသည့် ပုံစံ).
- Choose the natural Burmese first-person pronoun that best matches the protagonist's gender, age, and story tone (e.g., `ကျွန်တော်`, `ကျွန်မ`, or intense/fantasy `ငါ`). Stay 100% consistent across all 5 scenes.
- NEVER switch to third-person narrator voice (do NOT say the protagonist's own name as a narrator describing someone else unless they introduce themselves naturally, e.g. "ကျွန်တော်ဟာ ..."). Make the viewer feel like the protagonist is speaking directly to them from inside the story.

Follow these strict rules:
1. Exactly 5 scenes (`scene_number` 1 through 5, each ~10 seconds long, all in protagonist's 1st-person POV):
   - Scene 1 (0-10s | Hook): Immediate dramatic first-person hook grabbing attention in the first 3 seconds ("လူတိုင်းက ငါ့ကို... လို့ ထင်ခဲ့ကြတယ်" / shocking moment I experienced).
   - Scene 2 (10-20s | My World & Struggle): I describe my humiliation, curse, secret, or dark reality in first person.
   - Scene 3 (20-30s | The Turning Point / Betrayal): The shocking betrayal, accident, or fateful encounter from Chapter 1 as I lived through it.
   - Scene 4 (30-40s | My Awakening / Climax): The epic moment my hidden power awakens or the truth hits me — raw emotion and tension.
   - Scene 5 (40-50s | Cliffhanger & Call-to-Action): A chilling unresolved question spoken by me directly to the viewers, inviting them to read what happens next in my story.
2. `burmese_narration`:
   - Write natural, emotionally engaging spoken Burmese in Unicode (never Zawgyi).
   - Target total duration across all 5 scenes: ~48 to 52 seconds (roughly 9.5 to 10.5 seconds per scene, about 24-38 Burmese words / 2 punchy sentences per scene).
   - Output clean spoken text ONLY: NO quotes around stage directions, NO asterisks, NO hashtags, NO emojis, NO "Scene 1:" prefixes.
3. `image_prompt`:
   - Write in rich, vivid English.
   - Style: high-budget Anime / Korean Manhwa Fantasy webtoon key visual (cinematic dramatic lighting, rich atmospheric effects, sharp cel-shaded & painterly details, dynamic camera angle, vertical 9:16 portrait composition).
   - Maintain visual consistency for the main character's appearance (hair, outfit, aura) across all 5 scenes.
   - CRITICAL: Explicitly ensure the scene contains NO text, NO typography, NO letters, NO numbers, NO speech bubbles, NO UI, and NO watermarks.
"""


def _sanitize_narration(text: str) -> str:
    """Strip markdown artifacts or stray whitespace from Burmese narration."""
    cleaned = re.sub(r"[*_`#]+", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _sanitize_image_prompt(prompt: str) -> str:
    """Ensure English image prompt is clean and enforces no-text constraints."""
    cleaned = re.sub(r"\s+", " ", prompt).strip().rstrip(",")
    lower = cleaned.lower()
    if "no text" not in lower:
        cleaned = f"{cleaned}, no text, no letters, no watermark, no logo, no speech bubbles"
    return cleaned


def generate_promo_script(
    novel: NovelInput,
    api_key: str | None = None,
    model_name: str | None = DEFAULT_GEMINI_MODEL,
    models: list[str] | None = None,
    save_path: Path | None = None,
) -> PromoScript:
    """Call Gemini API (google-genai SDK) with JSON structured output and automatic model fallback."""
    resolved_key = (api_key or "").strip() or resolve_gemini_api_key()
    if not resolved_key:
        raise ValueError(
            "Windows Environment Variable ထဲတွင် GEMINI_API_KEY မတွေ့ပါ။ "
            "System/User Environment Variables တွင် GEMINI_API_KEY ထည့်ထားကြောင်း စစ်ဆေးပါ။"
        )

    candidate_models: list[str] = []
    if models:
        candidate_models = [normalize_gemini_model(m) for m in models if m.strip()]
    elif model_name:
        candidate_models = [normalize_gemini_model(model_name)]
    else:
        candidate_models = list(AVAILABLE_GEMINI_MODELS)

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=resolved_key)

    user_prompt = (
        "အောက်ပါ ဝတ္ထုအကျဉ်းချုပ် (Synopsis) နှင့် အခန်း (၁) (Chapter 1) ကို အခြေခံ၍ "
        "1) `title`: စာအုပ်အမည် (Book Title) သပ်သပ်၊ "
        "2) `hook_title`: ပထမ ၂ စက္ကန့် စာအုပ် cover intro တွင် ပြမည့် ဆွဲဆောင်မှုပြင်းထန်သော Hook Title သပ်သပ် (title နှင့် မတူရပါ)၊ "
        "3) **ဇာတ်လိုက်ကိုယ်တိုင် ပြန်ပြောပြနေသည့် First-Person POV ပုံစံ** (ဥပမာ - ကျွန်တော် / ကျွန်မ / ငါ၊ ဇာတ်လိုက်နဲ့ ကိုက်ညီသော အသုံးအနှုန်းတစ်မျိုးတည်းကို ၅ ခန်းလုံး တစ်သမတ်တည်းသုံးပါ) ဖြင့် "
        "စက္ကန့် ၅၀ စာ Webnovel Ad Recap Script (၁၀ စက္ကန့်စီ ၅ ပိုင်း / Scene ၅ ခု) နှင့် "
        "Anime/Manhwa Fantasy Image Prompt ၅ ခုကို JSON ပုံစံဖြင့် ဖန်တီးပေးပါ။\n\n"
        f"=== SYNOPSIS ===\n{novel.synopsis}\n\n"
        f"=== CHAPTER 1 ===\n{novel.chapter_1}\n"
    )

    response = None
    used_model = candidate_models[0]
    errors: list[str] = []

    for idx, current_model in enumerate(candidate_models, start=1):
        try:
            print(f"  Trying Gemini model [{idx}/{len(candidate_models)}]: {current_model}...")
            response = client.models.generate_content(
                model=current_model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=PromoScript,
                    temperature=0.8,
                ),
            )
            used_model = current_model
            break
        except Exception as exc:
            errors.append(f"{current_model}: {exc}")
            if idx < len(candidate_models):
                print(f"  Model '{current_model}' failed ({exc}). Falling back to next model...")

    if response is None:
        raise RuntimeError(
            "Gemini models အားလုံး ခေါ်ယူရာတွင် မအောင်မြင်ပါ:\n  - " + "\n  - ".join(errors)
        )

    print(f"  Script generated successfully with model: {used_model}")

    script: PromoScript | None = None
    if getattr(response, "parsed", None) is not None:
        parsed = response.parsed
        if isinstance(parsed, PromoScript):
            script = parsed
        else:
            script = PromoScript.model_validate(parsed)
    elif getattr(response, "text", None):
        script = PromoScript.model_validate_json(response.text)

    if script is None:
        raise RuntimeError("Gemini API returned an empty response. Please try again.")

    # Normalize ordering and sanitize outputs
    scenes_sorted = sorted(script.scenes, key=lambda s: s.scene_number)
    normalized_scenes = [
        Scene(
            scene_number=idx,
            burmese_narration=_sanitize_narration(scene.burmese_narration),
            image_prompt=_sanitize_image_prompt(scene.image_prompt),
        )
        for idx, scene in enumerate(scenes_sorted, start=1)
    ]
    hook_title_clean = _sanitize_narration(script.hook_title) if script.hook_title else ""
    script = PromoScript(
        title=script.title.strip(),
        hook_title=hook_title_clean,
        scenes=normalized_scenes,
    )

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return script


def load_promo_script(script_path: Path) -> PromoScript:
    """Load an already-generated script.json file."""
    if not script_path.is_file():
        raise FileNotFoundError(f"Script JSON not found: {script_path}")
    return PromoScript.model_validate_json(script_path.read_text(encoding="utf-8"))
