# မြန်မာဝတ္ထု 9:16 Promo Video အလိုအလျောက် ထုတ်လုပ်သည့် Tool (`advideo`)

ဝတ္ထုတစ်ပုဒ်၏ **Synopsis (အကျဉ်းချုပ်)** နှင့် **Chapter 1 (အခန်း ၁)** ကို ထည့်ပေးလိုက်ရုံဖြင့် စက္ကန့် ၄၀ ဝန်းကျင်ရှိသော **9:16 Vertical (1080x1920, 30fps, H.264)** Promo Video (`output_promo.mp4`) ကို အခမဲ့ Tools များဖြင့် အလိုအလျောက် ဖန်တီးပေးမည့် Python Automation Tool ဖြစ်ပါသည်။

---

## ပါဝင်သော လုပ်ဆောင်ချက်များ

1. **Input**: မြန်မာလိုရေးထားသော `synopsis` နှင့် `chapter_1` ကို `input.txt` ဖိုင်မှဖြစ်စေ၊ Terminal မှ တိုက်ရိုက်ဖြစ်စေ ထည့်သွင်းနိုင်ခြင်း။
2. **AI Script & Prompt Generation**: `google-genai` SDK (`gemini-2.5-flash` Free Tier + JSON Structured Output) ဖြင့် ဇာတ်ဝင်ခန်း (Scene) ၅ ခုစာ မြန်မာဇာတ်ကြောင်းပြော စာသား (`burmese_narration`) နှင့် Anime/Manhwa Fantasy အင်္ဂလိပ်ပုံဖော်စာသား (`image_prompt` — စာသားမပါ) ထုတ်ပေးခြင်း။
3. **AI Artwork Generation**: Pollinations.ai အခမဲ့ API (`model=flux`, `1080x1920`, `nologo=true`) ဖြင့် 9:16 ပုံ ၅ ပုံကို အလိုအလျောက် Download ဆွဲသိမ်းပေးခြင်း။
4. **မြန်မာအသံထွက် (TTS)**: အခမဲ့ `edge-tts` (`my-MM-ThihaNeural` သို့မဟုတ် `my-MM-NilarNeural`) ဖြင့် MP3 အသံဖိုင် ၅ ခု ထုတ်ပေးပြီး အသံတစ်ခုစီ၏ အချိန်အတိအကျ (duration) ကို တိုင်းတာပေးခြင်း။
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
```

### မြန်မာဖောင့် ထည့်သွင်းခြင်း (Optional)
စက်ထဲတွင် `Pyidaungsu` သို့မဟုတ် `Myanmar Text` ဖောင့်ရှိပါက Tool က အလိုအလျောက် ရှာဖွေအသုံးပြုပေးပါမည်။ အကယ်၍ `NotoSansMyanmar-Bold.ttf` ကို အသုံးပြုလိုပါက project folder ထဲတွင် `fonts/` folder ဆောက်ပြီး `fonts/NotoSansMyanmar-Bold.ttf` ဟု ထည့်ထားနိုင်ပါသည်။

---

## ၂။ `GEMINI_API_KEY` ထည့်သွင်းနည်း

1. [Google AI Studio (API Keys)](https://aistudio.google.com/apikey) သို့ ဝင်ရောက်ပြီး အခမဲ့ **Create API key** နှိပ်၍ API Key ကို ကူးယူပါ။
2. Project folder ထဲရှိ `.env.example` ဖိုင်ကို `.env` အမည်ဖြင့် ကူးယူ (Copy) ပါ။
3. `.env` ဖိုင်ကို ဖွင့်ပြီး သင့် API Key ကို အောက်ပါအတိုင်း ထည့်သွင်းသိမ်းဆည်းပါ —

```env
GEMINI_API_KEY=AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
GEMINI_MODEL=gemini-2.5-flash
TTS_VOICE=my-MM-ThihaNeural
WATERMARK_TEXT=MMNOVELCOMIC.COM
```

*(သို့မဟုတ်)* Terminal တွင် Environment Variable အဖြစ် တိုက်ရိုက်သတ်မှတ်နိုင်ပါသည် —

**Windows (PowerShell):**
```powershell
$env:GEMINI_API_KEY="AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

**macOS / Linux:**
```bash
export GEMINI_API_KEY="AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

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
# မိန်းကလေးအသံ (Nilar) ဖြင့် ထုတ်လုပ်ရန်
python main.py --voice my-MM-NilarNeural

# ယောက်ျားလေးအသံ (Thiha) ဖြင့် စကားပြောနှုန်း အနည်းငယ်မြန်ရန်
python main.py --voice my-MM-ThihaNeural --rate "+5%"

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
    ├── tts_generator.py     # edge-tts မြန်မာအသံထုတ်ခြင်းနှင့် Duration တိုင်းခြင်း
    ├── overlay_renderer.py  # Playwright / Pillow+raqm ဖြင့် မြန်မာစာတန်းထိုး & Watermark PNG
    └── video_composer.py    # MoviePy / FFmpeg Ken Burns Zoom + Audio + BGM -> MP4
```
