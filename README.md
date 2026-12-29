# မြန်မာဝတ္ထု 9:16 50s Recap Ad Studio (`advideo`)

ဝတ္ထုတစ်ပုဒ်၏ **Synopsis** နှင့် **Chapter 1** ကို **Web UI** ထဲ ထည့်ပေးလိုက်ရုံဖြင့် စက္ကန့် **၅၀** စာ Webnovel Recap Ad Script (**၁၀ စက္ကန့် × ၅ ခန်း**) နှင့် Anime/Manhwa Image Prompt ၅ ခု ထုတ်ပေးပြီး၊ သင်ကိုယ်တိုင် အပြင်မှာထုတ်ထားသော **ပုံ ၅ ပုံကို ပြန် Import လုပ်** ကာ **Final 9:16 Vertical (1080x1920, 30fps, H.264)** Recap Video (`output_promo.mp4`) ထုတ်လုပ်ပေးမည့် Tool ဖြစ်ပါသည်။

---

## Web UI အသုံးပြုနည်း (အဓိက နည်းလမ်း)

```cmd
cd /d C:\Users\User\.gemini\antigravity\scratch\advideo
.venv\Scripts\activate.bat
python app.py
```

Browser တွင် `http://127.0.0.1:8765` အလိုအလျောက် ပွင့်လာပါမည် —
1. **Step 1**: **Synopsis** နှင့် **Chapter 1** Textbox နှစ်ခုတွင် စာသားထည့်ပြီး **50s Recap Script နဲ့ Prompt ၅ ခု ထုတ်မယ်** နှိပ်ပါ။
2. **Step 2**: ထွက်လာသော Scene ၅ ခု (`0-10s`, `10-20s`, `20-30s`, `30-40s`, `40-50s`) ၏ Prompt ၅ ခုကို Copy ကူးပြီး အပြင်မှာ ပုံ ၅ ပုံထုတ်ပါ။ ပြီးလျှင် Scene တစ်ခုချင်းစီ (သို့) တစ်ခါတည်း ပုံ ၅ ပုံ ပြန် Import လုပ်ပေးပါ။
3. **Step 3**: Voice (`shoon`, `thazin`, `ko-banyar`, `htet-myat`), Watermark (`MMNOVELCOMIC.COM`), BGM MP3 ရွေးပြီး **Final Recap Video ထုတ်မယ်** နှိပ်ပါ → `output_promo.mp4` ကို တိုက်ရိုက်ကြည့်ရှုပြီး Download ဆွဲနိုင်ပါသည်။

*(CLI ဖြင့် အလိုအလျောက် Pollinations.ai ပုံဆွဲသည့် `python main.py` ကိုလည်း ဆက်လက်အသုံးပြုနိုင်ပါသည်။)*

---

## ပါဝင်သော လုပ်ဆောင်ချက်များ

1. **Input**: မြန်မာလိုရေးထားသော `synopsis` နှင့် `chapter_1` ကို `input.txt` ဖိုင်မှဖြစ်စေ၊ Terminal မှ တိုက်ရိုက်ဖြစ်စေ ထည့်သွင်းနိုင်ခြင်း။
2. **AI Script & Prompt Generation**: `google-genai` SDK + JSON Structured Output ဖြင့် `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite` model များကို အလိုအလျောက် Fallback စနစ်ဖြင့် သုံး၍ ဇာတ်ဝင်ခန်း (Scene) ၅ ခုစာ မြန်မာဇာတ်ကြောင်းပြော စာသား (`burmese_narration`) နှင့် Anime/Manhwa Fantasy အင်္ဂလိပ်ပုံဖော်စာသား (`image_prompt` — စာသားမပါ) ထုတ်ပေးခြင်း။
3. **AI Artwork Generation**: Pollinations.ai အခမဲ့ API (`model=flux`, `1080x1920`, `nologo=true`) ဖြင့် 9:16 ပုံ ၅ ပုံကို အလိုအလျောက် Download ဆွဲသိမ်းပေးခြင်း။
4. **မြန်မာအသံထွက် (TTS)**: Open-source **Nara Mini v1** ([`YeeNyunn/nara-mini-v1`](https://huggingface.co/YeeNyunn/nara-mini-v1), Local ONNX 24kHz) ဖြင့် မြန်မာအသံ (`shoon`, `thazin`, `ko-banyar`, `htet-myat`) ထုတ်ပေးပြီး အသံတစ်ခုစီ၏ အချိန်အတိအကျ (duration) ကို တိုင်းတာပေးခြင်း *(Optional fallback အဖြစ် `edge-tts` လည်း ပါဝင်သည်)*။
5. **မြန်မာစာတန်းထိုးနှင့် Watermark**: မြန်မာစာ မပျက်စေရန် MoviePy `TextClip` မသုံးဘဲ **Playwright (HTML/CSS)** (သို့မဟုတ် `Pillow + raqm`) ဖြင့် `NotoSansMyanmar-Bold.ttf` / `Pyidaungsu` ဖောင့်သုံး၍ အကြည်ရောင် `1080x1920` PNG စာတန်းထိုးနှင့် အောက်ခြေ အနီရောင် Watermark (`MMNOVELCOMIC.COM`) ထုတ်ပေးခြင်း။
6. **ဗီဒီယိုပေါင်းစပ်ခြင်း**: `moviepy` (သို့မဟုတ် `ffmpeg`) ဖြင့် ပုံတစ်ပုံစီတွင် ဖြည်းညင်းစွာ Zoom-in (Ken Burns) effect ထည့်ကာ စာတန်းထိုး PNG၊ MP3 အသံနှင့် နောက်ခံတီးလုံး (`bgm.mp3` ရှိလျှင် အသံတိုးတိုးလေး) ရောစပ်ပြီး `output_promo.mp4` (H.264, 30fps) အဖြစ် Export လုပ်ပေးခြင်း။

---

## ၁။ လိုအပ်သည်များ ထည့်သွင်းနည်း (Installation)

Python 3.10 နှင့်အထက် လိုအပ်ပါသည်။

```bash
# 1. Repository ကို Clone လုပ်ပါ
git clone https://github.com/dxym29/advideo.git
cd advideo

# 2. Virtual Environment ဖန်တီးပြီး ဖွင့်ပါ (အကြံပြုပါသည်)
python -m venv .venv

# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Python Libraries များ Install လုပ်ပါ
pip install -r requirements.txt

# 4. မြန်မာစာတန်းထိုး PNG ထုတ်ရန် Playwright Chromium Install လုပ်ပါ
playwright install chromium

# 5. Nara Mini v1 (မြန်မာ Local TTS) ကို Download ဆွဲပြီး ၎င်း၏ dependencies များ Install လုပ်ပါ
hf download YeeNyunn/nara-mini-v1 --local-dir models/nara-mini-v1
pip install -r models/nara-mini-v1/requirements.txt
```

*(မှတ်ချက် — `models/nara-mini-v1` မရှိသေးပါက `python main.py` run ချိန်တွင် Hugging Face မှ အလိုအလျောက် Download ဆွဲပေးပါမည်။ ရှိပြီးသား folder ရှိပါက `--nara-dir <path>` ဖြင့် ညွှန်ပေးနိုင်ပါသည်။)*

### မြန်မာဖောင့် ထည့်သွင်းခြင်း (Optional)
စက်ထဲတွင် `Pyidaungsu` သို့မဟုတ် `Myanmar Text` ဖောင့်ရှိပါက Tool က အလိုအလျောက် ရှာဖွေအသုံးပြုပေးပါမည်။ အကယ်၍ `NotoSansMyanmar-Bold.ttf` ကို အသုံးပြုလိုပါက project folder ထဲတွင် `fonts/` folder ဆောက်ပြီး `fonts/NotoSansMyanmar-Bold.ttf` ဟု ထည့်ထားနိုင်ပါသည်။

---

## ၂။ `GEMINI_API_KEY` (Windows Environment Variable) နှင့် Models

Tool သည် **Windows Environment Variable (`GEMINI_API_KEY`)** ထဲတွင် ထည့်ထားပြီးသား API Key ကို ဦးစားပေး အလိုအလျောက် ဖတ်သုံးပါသည်။ ထို့ကြောင့် Windows Environment Variable ထည့်ထားပြီးသားဆိုပါက `.env` ဖိုင် ထပ်ဆောက်ရန် မလိုအပ်ပါ။

မထည့်ရသေးပါက —
1. [Google AI Studio (API Keys)](https://aistudio.google.com/apikey) မှ အခမဲ့ API Key ရယူပါ။
2. Windows System/User Environment Variables တွင် `GEMINI_API_KEY` အမည်ဖြင့် သိမ်းဆည်းပါ (သို့မဟုတ် PowerShell တွင် အောက်ပါအတိုင်း အမြဲတမ်း သိမ်းနိုင်သည်) —

```powershell
setx GEMINI_API_KEY "AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

*(ထည့်ပြီးနောက် Terminal အသစ်ပြန်ဖွင့်ပါ။ `.env` ဖိုင်ကိုလည်း Optional fallback အဖြစ် သုံးနိုင်ပါသည်။)*

### အသုံးပြုထားသော Gemini Models (Auto-Fallback Chain)
Default အနေဖြင့် အောက်ပါ ၄ မျိုးကို အစဉ်လိုက် စမ်းသုံးပြီး Quota ပြည့်လျှင် / မရလျှင် နောက် Model သို့ အလိုအလျောက် ပြောင်းသုံးပေးပါသည် —
1. `gemini-3.6-flash`
2. `gemini-3.8-flash`
3. `gemini-3.1-flash-lite`
4. `gemini-3.5-flash-lite`

---

## ၃။ အသုံးပြုနည်း (How to Run)

### နည်းလမ်း (က) — `input.txt` ဖိုင်ဖြင့် Run ခြင်း (အလွယ်ဆုံး)

`input.txt` ဖိုင်ထဲတွင် သင့်ဝတ္ထု၏ အကျဉ်းချုပ်နှင့် အခန်း ၁ ကို အောက်ပါပုံစံအတိုင်း ထည့်ရေးပါ —

```text
[SYNOPSIS]
ဒီနေရာမှာ ဝတ္ထုအကျဉ်းချုပ်ကို မြန်မာလို ထည့်ပါ...

[CHAPTER_1]
ဒီနေရာမှာ အခန်း (၁) စာသားကို မြန်မာလို ထည့်ပါ...
```

ထို့နောက် Run ပါ —

```bash
python main.py
```

### နည်းလမ်း (ခ) — Terminal မှ တိုက်ရိုက်ရိုက်ထည့်၍ Run ခြင်း

```bash
python main.py --interactive
```

Terminal တွင် Synopsis နှင့် Chapter 1 ကို Paste လုပ်ပြီး တစ်ပိုင်းစီအဆုံး၌ စာကြောင်းအသစ်မှာ `END` ဟု ရိုက်၍ Enter နှိပ်ပါ။

### နောက်ခံတီးလုံး (BGM) ထည့်လိုလျှင်
Project folder ထဲတွင် `bgm.mp3` အမည်ဖြင့် တီးလုံးဖိုင်တစ်ခု ထည့်ထားလိုက်ရုံဖြင့် Tool က အလိုအလျောက် အသံတိုးတိုးလေး ရောထည့်ပေးပါမည်။

---

## ၄။ အသုံးဝင်သော CLI Options များ

```bash
# စိတ်ကြိုက် Gemini Model ရွေးသုံးရန် (3.6-flash, 3.8-flash, 3.1-flash-lite, 3.5-flash-lite)
python main.py --model gemini-3.8-flash
python main.py --model 3.5-flash-lite

# ရွေးထားသော model တစ်ခုတည်းသာ သုံးရန် (fallback မလုပ်ဘဲ)
python main.py --model 3.1-flash-lite --no-model-fallback

# Nara Mini v1 အသံရွေးချယ်ရန် (shoon, thazin, ko-banyar, htet-myat)
python main.py --voice ko-banyar
python main.py --voice thazin
python main.py --voice htet-myat

# စက်ထဲတွင် ရှိပြီးသား Nara Mini v1 folder ကို သုံးရန်
python main.py --nara-dir C:\path\to\nara-mini-v1 --nara-threads 4

# Optional: edge-tts ဖြင့် ပြောင်းသုံးလိုလျှင်
python main.py --tts-engine edge --voice my-MM-ThihaNeural

# FFmpeg engine ဖြင့် ပိုမိုမြန်ဆန်စွာ ဗီဒီယိုထုတ်ရန်
python main.py --video-engine ffmpeg

# ထုတ်ပြီးသား output/script.json ကို ပြန်ပြင်ပြီး ဗီဒီယိုပြန်ထုတ်ရန် (Gemini ထပ်မခေါ်ဘဲ)
python main.py --from-script output/script.json

# ပုံများလည်း ထပ်မဆွဲဘဲ ရှိပြီးသားပုံများဖြင့် ပြန်ပေါင်းရန်
python main.py --from-script output/script.json --skip-images

# စိတ်ကြိုက်ဖောင့်နှင့် output ဖိုင်အမည် သတ်မှတ်ရန်
python main.py --font fonts/NotoSansMyanmar-Bold.ttf --output my_novel_promo.mp4
```

---

## ဖိုင်ဖွဲ့စည်းပုံ (Project Structure)

```text
advideo/
├── main.py                  # အဓိက Run ရမည့် CLI ဖိုင်
├── input.txt                # ဝတ္ထု Synopsis နှင့် Chapter 1 ထည့်ရန် နမူနာဖိုင်
├── requirements.txt         # လိုအပ်သော Python packages များ
├── .env.example             # GEMINI_API_KEY ထည့်ရန် နမူနာဖိုင်
├── .gitignore
├── README.md
└── src/
    ├── config.py            # Setting များနှင့် မြန်မာဖောင့် ရှာဖွေရေး
    ├── input_loader.py      # input.txt / Terminal မှ စာသားဖတ်ယူခြင်း
    ├── script_generator.py  # Gemini 2.5 Flash Structured Output (5 scenes)
    ├── image_generator.py   # Pollinations.ai 1080x1920 AI ပုံ Download ဆွဲခြင်း
    ├── tts_generator.py     # Nara Mini v1 (Local ONNX) / edge-tts မြန်မာအသံထုတ်ခြင်းနှင့် Duration တိုင်းခြင်း
    ├── overlay_renderer.py  # Playwright / Pillow+raqm ဖြင့် မြန်မာစာတန်းထိုး & Watermark PNG
    └── video_composer.py    # MoviePy / FFmpeg Ken Burns Zoom + Audio + BGM -> MP4
```
