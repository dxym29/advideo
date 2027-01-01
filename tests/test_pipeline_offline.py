"""Offline unit and integration tests for the Burmese Novel Promo Video pipeline."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from pydantic import ValidationError

from src.config import (
    AVAILABLE_GEMINI_MODELS,
    AVAILABLE_NARA_VOICES,
    PROJECT_ROOT,
    discover_myanmar_font,
    normalize_gemini_model,
    normalize_nara_voice,
    resolve_gemini_api_key,
    resolve_gemini_models,
)
from src.image_generator import build_pollinations_url, _normalize_image_bytes
from src.input_loader import load_from_file, parse_input_text
from src.overlay_renderer import build_overlay_html
from src.script_generator import PromoScript, Scene, _sanitize_image_prompt, _sanitize_narration
from src.tts_generator import build_nara_command, generate_all_scene_audio, measure_audio_duration
from src.video_composer import SceneAsset, compose_promo_video


class TestOfflinePipeline(unittest.TestCase):
    def test_single_line_subtitle_splitting_and_intro_cover(self) -> None:
        from src.overlay_renderer import (
            TOP_BANNER_Y,
            build_intro_cover_composite,
            build_intro_overlay_html,
            compute_cue_timings,
            split_burmese_into_lines,
        )

        # Cleared below TikTok top search bar
        self.assertGreaterEqual(TOP_BANNER_Y, 200)

        narration = (
            "လူတိုင်းက ငါ့ကို အမှိုက်ကောင်လို့ လှောင်ပြောင်ခဲ့ကြတယ်။ "
            "ဒါပေမဲ့ အဲဒီလပြည့်ညမှာ သွေးနီဓားဝိညာဉ် နိုးထလာတဲ့အခါ တစ်လောကလုံး တုန်လှုပ်သွားခဲ့တယ်။"
        )
        lines = split_burmese_into_lines(narration)
        self.assertGreaterEqual(len(lines), 2)
        for line in lines:
            self.assertNotIn("\n", line)

        timings = compute_cue_timings(lines, 10.0)
        self.assertEqual(len(timings), len(lines))
        self.assertAlmostEqual(timings[0][1], 0.0, places=3)
        self.assertAlmostEqual(timings[-1][2], 10.0, places=3)
        for idx in range(1, len(timings)):
            self.assertAlmostEqual(timings[idx][1], timings[idx - 1][2], places=3)

        intro_html = build_intro_overlay_html(
            book_title="သွေးနီဓားဝိညာဉ်",
            hook_title="လူတိုင်းလှောင်ခဲ့တဲ့ ငါက နဂါးနက်အင်ပါယာရဲ့ သခင်ဖြစ်လာခဲ့တယ်",
            top_banner_text="အခမဲ့ အစအဆုံး ဖတ်လို့ရပါပြီ",
        )
        self.assertIn("သွေးနီဓားဝိညာဉ်", intro_html)
        self.assertIn("လူတိုင်းလှောင်ခဲ့တဲ့ ငါက နဂါးနက်အင်ပါယာရဲ့ သခင်ဖြစ်လာခဲ့တယ်", intro_html)
        self.assertIn(f"top: {TOP_BANNER_Y}px", intro_html)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cov_src = tmp_dir / "raw_cover.png"
            cov_out = tmp_dir / "intro_composite.jpg"
            Image.new("RGB", (600, 900), (140, 25, 45)).save(cov_src)
            build_intro_cover_composite(cov_src, cov_out)
            self.assertTrue(cov_out.is_file())
            with Image.open(cov_out) as img:
                self.assertEqual(img.size, (1080, 1920))

    def test_auto_bgm_generator(self) -> None:
        from src.bgm_generator import ensure_default_bgm

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            bgm_file = ensure_default_bgm(tmp_dir, duration_sec=3.0)
            self.assertTrue(bgm_file.is_file())
            self.assertGreater(bgm_file.stat().st_size, 10_000)
            dur = measure_audio_duration(bgm_file)
            self.assertAlmostEqual(dur, 3.0, delta=0.2)

    def test_web_ui_template_and_image_upload_helper(self) -> None:
        import base64
        import io
        from app import UI_HTML_PATH, _save_uploaded_scene_image
        from src.config import PipelineConfig

        self.assertTrue(UI_HTML_PATH.is_file())
        html = UI_HTML_PATH.read_text(encoding="utf-8")
        self.assertIn("synopsisInput", html)
        self.assertIn("chapterInput", html)
        self.assertIn("50s Recap", html)
        self.assertIn("MMNOVELCOMIC.COM", html)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cfg = PipelineConfig(output_dir=tmp_dir / "output", final_video_path=tmp_dir / "out.mp4")

            buf = io.BytesIO()
            Image.new("RGB", (512, 768), (25, 45, 95)).save(buf, format="PNG")
            data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

            saved = _save_uploaded_scene_image(cfg, 1, data_url)
            self.assertTrue(saved.is_file())
            with Image.open(saved) as out_img:
                self.assertEqual(out_img.size, (1080, 1920))

    def test_sample_input_txt_loads(self) -> None:
        novel = load_from_file(PROJECT_ROOT / "input.txt")
        self.assertGreater(len(novel.synopsis), 20)
        self.assertGreater(len(novel.chapter_1), 20)

    def test_parse_variants(self) -> None:
        burmese_text = "အကျဉ်းချုပ်:\nအကျဉ်းချုပ်စာသား\n\nအခန်း (၁):\nအခန်းတစ်စာသား"
        parsed = parse_input_text(burmese_text)
        self.assertEqual(parsed.synopsis, "အကျဉ်းချုပ်စာသား")
        self.assertEqual(parsed.chapter_1, "အခန်းတစ်စာသား")

        divider_text = "My synopsis\n---\nMy chapter one"
        parsed2 = parse_input_text(divider_text)
        self.assertEqual(parsed2.synopsis, "My synopsis")
        self.assertEqual(parsed2.chapter_1, "My chapter one")

    def test_gemini_model_aliases_and_windows_env_resolution(self) -> None:
        self.assertEqual(normalize_gemini_model("3.6 flash"), "gemini-3.6-flash")
        self.assertEqual(normalize_gemini_model("3.8-flash"), "gemini-3.8-flash")
        self.assertEqual(normalize_gemini_model("3.1 flash lite"), "gemini-3.1-flash-lite")
        self.assertEqual(normalize_gemini_model("3.5 flashlite"), "gemini-3.5-flash-lite")

        chain = resolve_gemini_models(preferred_model="3.8 flash")
        self.assertEqual(chain[0], "gemini-3.8-flash")
        for m in AVAILABLE_GEMINI_MODELS:
            self.assertIn(m, chain)

        # Verify env resolution reads GEMINI_API_KEY without printing it
        self.assertIsInstance(resolve_gemini_api_key(), str)

    def test_nara_mini_v1_voice_normalization_and_local_runner(self) -> None:
        self.assertEqual(normalize_nara_voice("shoon"), "shoon")
        self.assertEqual(normalize_nara_voice("ko banyar"), "ko-banyar")
        self.assertEqual(normalize_nara_voice("Htet Myat"), "htet-myat")
        self.assertEqual(set(AVAILABLE_NARA_VOICES), {"shoon", "thazin", "ko-banyar", "htet-myat"})

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            fake_nara = tmp_dir / "nara-mini-v1"
            fake_nara.mkdir()
            # Create a lightweight mock synthesize.py that writes a real 24kHz 1.2s WAV
            (fake_nara / "synthesize.py").write_text(
                "import argparse, wave, struct\n"
                "p = argparse.ArgumentParser()\n"
                "p.add_argument('--voice', required=True)\n"
                "p.add_argument('--text', required=True)\n"
                "p.add_argument('--output', required=True)\n"
                "p.add_argument('--threads', type=int, default=None)\n"
                "a = p.parse_args()\n"
                "with wave.open(a.output, 'wb') as wf:\n"
                "    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000)\n"
                "    wf.writeframes(struct.pack('<' + 'h'*28800, *([0]*28800)))\n",
                encoding="utf-8",
            )

            cmd = build_nara_command(
                nara_dir=fake_nara,
                text="မင်္ဂလာပါ",
                output_wav=tmp_dir / "sample.wav",
                voice="ko banyar",
                threads=4,
            )
            self.assertIn("--voice", cmd)
            self.assertIn("ko-banyar", cmd)
            self.assertIn("--threads", cmd)

            scenes = [
                Scene(
                    scene_number=1,
                    burmese_narration="သွေးနီဓားဝိညာဉ် နိုးထလာပြီ။",
                    image_prompt="Anime fantasy warrior glowing sword, no text",
                )
            ]
            out_audio = generate_all_scene_audio(
                scenes=scenes,
                output_dir=tmp_dir / "audio",
                voice="ko-banyar",
                engine="nara",
                nara_model_dir=fake_nara,
                nara_threads=2,
            )
            self.assertEqual(len(out_audio), 1)
            self.assertTrue(out_audio[0].audio_path.is_file())
            self.assertAlmostEqual(out_audio[0].duration, 1.2, delta=0.01)

    def test_script_schema_and_sanitizers(self) -> None:
        scenes = [
            Scene(
                scene_number=i,
                burmese_narration=f"မြန်မာဇာတ်ကြောင်းပြော အခန်း {i} ဖြစ်ပါတယ်။",
                image_prompt=f"Anime manhwa dark fantasy hero standing under crimson moon, scene {i}",
            )
            for i in range(1, 6)
        ]
        script = PromoScript(title="သွေးနီဓားဝိညာဉ်", scenes=scenes)
        self.assertEqual(len(script.scenes), 5)

        with self.assertRaises(ValidationError):
            PromoScript(title="Invalid", scenes=scenes[:4])

        self.assertEqual(_sanitize_narration("**မင်းခန့်**  နိုးထလာပြီ"), "မင်းခန့် နိုးထလာပြီ")
        sanitized_prompt = _sanitize_image_prompt("Dark fantasy warrior in rain")
        self.assertIn("no text", sanitized_prompt.lower())

    def test_pollinations_url_format_and_image_normalization(self) -> None:
        url = build_pollinations_url("anime fantasy warrior, glowing sword")
        self.assertTrue(url.startswith("https://image.pollinations.ai/prompt/"))
        self.assertTrue(url.endswith("?width=1080&height=1920&model=flux&nologo=true"))
        self.assertNotIn(" ", url)

        import io

        buf = io.BytesIO()
        Image.new("RGB", (600, 800), (40, 20, 80)).save(buf, format="PNG")
        normalized = _normalize_image_bytes(buf.getvalue(), 1080, 1920)
        self.assertEqual(normalized.size, (1080, 1920))
        self.assertEqual(normalized.mode, "RGB")

    def test_overlay_html_contains_burmese_and_red_watermark(self) -> None:
        font = discover_myanmar_font()
        html_doc = build_overlay_html(
            subtitle_text="သွေးနီဓားဝိညာဉ် နိုးထလာပြီ။",
            watermark_text="MMNOVELCOMIC.COM",
            font_path=font,
        )
        self.assertIn("သွေးနီဓားဝိညာဉ် နိုးထလာပြီ။", html_doc)
        self.assertIn("MMNOVELCOMIC.COM", html_doc)
        self.assertIn("#FF1E2D", html_doc)
        self.assertNotIn("အခမဲ့ အစအဆုံး ဖတ်လို့ရပါပြီ", html_doc)
        if font is not None:
            self.assertIn("@font-face", html_doc)

        html_with_banner = build_overlay_html(
            subtitle_text="သွေးနီဓားဝိညာဉ် နိုးထလာပြီ။",
            watermark_text="MMNOVELCOMIC.COM",
            font_path=font,
            top_banner_text="အခမဲ့ အစအဆုံး ဖတ်လို့ရပါပြီ",
        )
        self.assertIn("အခမဲ့ အစအဆုံး ဖတ်လို့ရပါပြီ", html_with_banner)
        self.assertIn("top-banner-wrap", html_with_banner)

    def test_ffmpeg_video_composition_with_bgm(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("ffmpeg/ffprobe not available in test environment")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            assets: list[SceneAsset] = []

            for i in range(1, 6):
                img_path = tmp_dir / f"scene_{i}.jpg"
                ov_path = tmp_dir / f"scene_{i}.png"
                aud_path = tmp_dir / f"scene_{i}.mp3"

                # Create 1080x1920 artwork
                img = Image.new("RGB", (1080, 1920), (20 * i, 30, 70 + 20 * i))
                draw = ImageDraw.Draw(img)
                draw.ellipse((240, 420, 840, 1020), fill=(220, 60, 80))
                img.save(img_path, format="JPEG")

                # Create transparent 1080x1920 RGBA overlay
                ov = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
                ov_draw = ImageDraw.Draw(ov)
                ov_draw.rounded_rectangle((64, 1460, 1016, 1680), radius=24, fill=(10, 12, 22, 180))
                ov_draw.rectangle((340, 1800, 740, 1840), fill=(255, 30, 45, 255))
                ov.save(ov_path, format="PNG")

                # Generate 1.0s synthetic MP3 audio
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"sine=frequency={300 + i * 50}:duration=1.0",
                        "-c:a",
                        "libmp3lame",
                        "-q:a",
                        "5",
                        str(aud_path),
                    ],
                    check=True,
                    capture_output=True,
                )
                dur = measure_audio_duration(aud_path)
                self.assertAlmostEqual(dur, 1.0, delta=0.15)
                assets.append(
                    SceneAsset(
                        scene_number=i,
                        image_path=img_path,
                        overlay_path=ov_path,
                        audio_path=aud_path,
                        duration=dur,
                    )
                )

            # Generate 2.0s synthetic BGM MP3 (tests looping across 5.0s total video)
            bgm_path = tmp_dir / "bgm.mp3"
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=180:duration=2.0",
                    "-c:a",
                    "libmp3lame",
                    "-q:a",
                    "5",
                    str(bgm_path),
                ],
                check=True,
                capture_output=True,
            )

            out_mp4 = tmp_dir / "output_promo.mp4"
            compose_promo_video(
                assets=assets,
                output_path=out_mp4,
                bgm_path=bgm_path,
                engine="ffmpeg",
            )

            self.assertTrue(out_mp4.is_file())
            self.assertGreater(out_mp4.stat().st_size, 10_000)

            probe = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=codec_name,width,height,r_frame_rate",
                    "-of",
                    "csv=p=0",
                    str(out_mp4),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            codec, width, height, fps = probe.stdout.strip().split(",")
            self.assertEqual(codec, "h264")
            self.assertEqual(int(width), 1080)
            self.assertEqual(int(height), 1920)
            self.assertEqual(fps, "30/1")


if __name__ == "__main__":
    unittest.main()
