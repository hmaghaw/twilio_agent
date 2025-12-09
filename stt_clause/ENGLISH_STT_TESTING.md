# 🇺🇸 English STT Testing Guide

## 🎯 Quick Test Commands

You have several options for testing English STT:

---

## Option 1: Test with Tone (Quick, No Setup)

The test tone has already been created:

```bash
# Test all providers with the tone
python test_stt.py --provider all --file english.wav
```

**Note:** This tests the technical functionality but won't produce meaningful transcripts since it's just a tone.

---

## Option 2: Create Real English Speech (Recommended)

### Method A: Using gTTS (Text-to-Speech)

```bash
# 1. Install dependencies
pip install gtts pydub

# 2. Install ffmpeg
# Mac:
brew install ffmpeg

# Windows (with chocolatey):
choco install ffmpeg

# Linux:
sudo apt-get install ffmpeg

# 3. Generate English speech sample
python create_english_sample.py

# 4. Test
python test_stt.py --provider all --file english.wav
```

### Method B: Record Your Own Voice (Best!)

**On Windows:**
1. Open Voice Recorder app
2. Click record and say: "Hello, I would like to order a burger and fries please"
3. Stop recording
4. Export/Save as `english.wav`
5. Move to the test directory

**On Mac:**
1. Open QuickTime Player
2. File → New Audio Recording
3. Record: "Hello, I would like to order a burger and fries please"
4. Save as `english.mov`
5. Convert to WAV:
```bash
ffmpeg -i english.mov -ar 16000 -ac 1 english.wav
```

**On Phone:**
1. Record voice memo
2. Transfer to computer
3. Convert to WAV if needed

---

## Option 3: Use Online Sample

Download a sample English audio file:

```bash
# Download sample (example URLs)
wget https://www2.cs.uic.edu/~i101/SoundFiles/BabyElephantWalk60.wav -O english.wav

# Or use any English speech audio you have
cp /path/to/your/english-speech.wav english.wav
```

---

## 🧪 Complete Testing Flow

### Step 1: Create/Get English Audio

Choose one method above to get `english.wav`

### Step 2: Test All Providers

```bash
# Test all providers
python test_stt.py --provider all --file english.wav

# Expected output:
# 🔷 OPENAI_WHISPER
#   file       ✅    1.2s
#     → Hello, I would like to order a burger and fries please.
#   stream     ✅    1.4s
#     → Hello, I would like to order a burger and fries please.
#
# 🔷 DEEPGRAM
#   file       ✅    0.8s
#     → Hello, I would like to order a burger and fries please.
#   stream     ✅    0.9s
#     → Hello, I would like to order a burger and fries please.
```

### Step 3: Test Language Detection

```bash
# Auto-detect that it's English
python test_stt.py --provider openai_whisper --file english.wav --mode detect

# Expected:
# 🌍 Detected Language: en-US
```

### Step 4: Compare Providers

```bash
# See which is fastest/most accurate
python test_stt.py --provider all --file english.wav --mode all
```

---

## 📊 Expected Results

### With Real English Speech:

```
================================================================================
🎯 Testing 6 providers with: english.wav
================================================================================

🔷 OPENAI_WHISPER
  file       ✅    1.23s
    → Hello, I would like to order a burger and fries please.
  stream     ✅    1.45s
    → Hello, I would like to order a burger and fries please.

🔷 DEEPGRAM
  file       ✅    0.87s
    → Hello, I would like to order a burger and fries, please.
  stream     ✅    0.92s
    → Hello, I would like to order a burger and fries, please.

🔷 GEMINI_2.5_FLASH
  file       ✅    2.45s
    → Hello. I would like to order a burger and fries, please.
  stream     ✅    2.50s
    → Hello. I would like to order a burger and fries, please.

🔷 ASSEMBLYAI
  file       ✅    2.15s
    → Hello, I would like to order a burger and fries, please.
  stream     ✅    2.20s
    → Hello, I would like to order a burger and fries, please.

🔷 GOOGLE_STT
  file       ✅    1.56s
    → Hello I would like to order a burger and fries please
  stream     ✅    1.61s
    → Hello I would like to order a burger and fries please

🔷 ELEVENLABS_STT
  file       ⚠️   Not available
  stream     ⚠️   Not available
```

---

## 🎯 Test Phrases for Different Scenarios

### Simple Order:
```
"Hello, I would like to order a burger and fries please."
```

### Complex Order:
```
"Hi, I'd like a cheeseburger with no onions, large fries, and a medium Coke please."
```

### With Numbers:
```
"I need to order 3 pizzas, 2 large sodas, and 1 salad for delivery to 123 Main Street."
```

### With Names:
```
"My name is John Smith, and I'd like to place an order for pickup at 3:30 PM."
```

### Fast Speech:
```
Speak quickly: "Burger, fries, coke, that's it, thanks."
```

### Accented Speech:
Record yourself with your natural accent.

---

## 🔬 Test Variations

### Test Different Audio Quality:

```bash
# Clear audio (recommended)
python test_stt.py --provider all --file clear_english.wav

# Noisy audio (test robustness)
python test_stt.py --provider all --file noisy_english.wav

# Phone quality (8kHz)
python test_stt.py --provider all --file phone_english.wav
```

### Test Different Accents:

```bash
# American English
python test_stt.py --provider all --file american_english.wav --language en-US

# British English
python test_stt.py --provider all --file british_english.wav --language en-GB

# Australian English
python test_stt.py --provider all --file australian_english.wav --language en-AU
```

---

## 💡 Pro Tips

### 1. Record Real Voice for Best Testing

```bash
# Your own voice is the best test!
# - Tests your actual use case
# - Tests your accent
# - Tests real-world conditions
```

### 2. Test Common Phrases

Create audio files for phrases your users will actually say:
- Menu item names
- Common orders
- Questions they ask
- Phone numbers / addresses

### 3. Compare Providers

```bash
# Test same audio with all providers
python test_stt.py --provider all --file my_voice.wav

# Note differences in:
# - Accuracy
# - Speed
# - Punctuation
# - Capitalization
```

---

## 🚀 Quick Start (Right Now)

Since you don't have gtts installed yet, here's the fastest path:

### Method 1: Use Existing Audio (30 seconds)

```bash
# If you have any English audio file
python test_stt.py --provider openai_whisper --file /path/to/any/english-audio.wav
```

### Method 2: Record on Phone (2 minutes)

1. Record voice memo: "Hello, I would like to order a burger and fries"
2. Email to yourself
3. Download and save as `english.wav`
4. Test:
```bash
python test_stt.py --provider all --file english.wav
```

### Method 3: Install gTTS (5 minutes)

```bash
# Install dependencies
pip install gtts pydub
brew install ffmpeg  # or appropriate for your OS

# Generate sample
python create_english_sample.py

# Test
python test_stt.py --provider all --file english.wav
```

---

## 📊 English vs Arabic Comparison

Test both to compare:

```bash
# Test English
python test_stt.py --provider all --file english.wav --language en-US

# Test Arabic
python test_stt.py --provider all --file arabic.wav --language ar-SA

# Compare:
# - Speed (should be similar)
# - Accuracy (should be similar)
# - Formatting (punctuation, etc.)
```

---

## 🎯 What to Look For

When testing English STT:

### ✅ Good Signs:
- Correct words
- Proper punctuation
- Correct capitalization
- Fast response (<2s)
- Same results in file and stream mode

### ⚠️ Issues to Note:
- Missing words
- Wrong words (especially similar sounding)
- No punctuation
- Slow response (>3s)
- Different results between file and stream

---

## 📝 Test Report Template

```
Test Date: [date]
Audio File: english.wav
Text: "Hello, I would like to order a burger and fries please."

Provider: OpenAI Whisper
✅ Transcript: "Hello, I would like to order a burger and fries, please."
⏱️ Speed: 1.23s
⭐ Accuracy: 100%

Provider: Deepgram
✅ Transcript: "Hello, I would like to order a burger and fries, please."
⏱️ Speed: 0.87s
⭐ Accuracy: 100%

Winner: Deepgram (fastest with perfect accuracy)
```

---

## ✅ Summary

**To test English STT:**

1. **Quick test** (now):
   ```bash
   python test_stt.py --provider openai_whisper --file english.wav
   ```
   *(Uses test tone - proves technical functionality)*

2. **Real test** (recommended):
   - Record your voice saying a test phrase
   - Save as `english.wav`
   - Run: `python test_stt.py --provider all --file english.wav`

3. **Best test** (comprehensive):
   - Install: `pip install gtts pydub && brew install ffmpeg`
   - Generate: `python create_english_sample.py`
   - Test: `python test_stt.py --provider all --file english.wav --mode all`

**What you're testing:**
- ✅ English recognition accuracy
- ✅ Speed comparison across providers
- ✅ Stream vs file mode consistency
- ✅ Language detection (should detect en-US)

**Ready to test!** 🚀
