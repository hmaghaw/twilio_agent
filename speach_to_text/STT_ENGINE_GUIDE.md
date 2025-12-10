# 📋 STT_ENGINE Configuration Guide

## ✅ Yes! phone_call_stt.py Reads from .env

**How it works:**

```python
# phone_call_stt.py
from dotenv import load_dotenv
load_dotenv()  # ✅ Loads .env file

# When you create PhoneCallSTT():
stt = PhoneCallSTT()  # No engine parameter

# It calls get_stt_provider(None)
# Which calls STTFactory.create(None)
# Which reads: os.getenv('STT_ENGINE', 'elevenlabs')
# ✅ Automatically uses STT_ENGINE from .env!
```

---

## 🎯 Valid STT_ENGINE Values

### Primary Names (Recommended):

```bash
STT_ENGINE=elevenlabs          # ⚡ Fastest (0.68s)
STT_ENGINE=openai_whisper      # 🎯 Most accurate (95%+)
STT_ENGINE=deepgram            # ⚖️ Balanced (0.9s + 94%+)
STT_ENGINE=gemini              # 💰 FREE tier
STT_ENGINE=amazon_transcribe   # ☁️ AWS integration
```

### Aliases (Also Valid):

```bash
# OpenAI Whisper
STT_ENGINE=whisper             # Alias for openai_whisper

# Gemini
STT_ENGINE=gemini_2.5_flash    # Alias for gemini

# ElevenLabs
STT_ENGINE=elevenlabs_stt      # Alias for elevenlabs

# Amazon Transcribe
STT_ENGINE=aws_transcribe      # Alias for amazon_transcribe
```

---

## 📝 Complete .env Example

```bash
# ==========================================
# STT Provider Selection
# ==========================================

# Choose your STT provider (default: elevenlabs)
STT_ENGINE=elevenlabs

# ==========================================
# Provider API Keys
# ==========================================
# Add only the keys for providers you want to use

# ElevenLabs (recommended - fastest)
ELEVENLABS_API_KEY=your-elevenlabs-key

# OpenAI Whisper (most accurate)
OPENAI_API_KEY=sk-proj-your-openai-key
WHISPER_MODEL=whisper-1

# Deepgram (fast + accurate)
DEEPGRAM_API_KEY=your-deepgram-key
DEEPGRAM_MODEL=nova-2

# Google Gemini (free tier)
GOOGLE_API_KEY=your-google-ai-key
GEMINI_MODEL=gemini-2.0-flash-exp

# Amazon Transcribe
AWS_ACCESS_KEY_ID=your-aws-access-key
AWS_SECRET_ACCESS_KEY=your-aws-secret-key
AWS_REGION=us-east-1
```

---

## 🚀 Usage Examples

### Example 1: Default (No .env file)

```python
from phone_call_stt import PhoneCallSTT

# No STT_ENGINE set
# Defaults to: elevenlabs (fastest)
stt = PhoneCallSTT()
```

### Example 2: Using .env file

```bash
# .env
STT_ENGINE=openai_whisper
OPENAI_API_KEY=sk-proj-your-key
```

```python
from phone_call_stt import PhoneCallSTT

# Automatically reads STT_ENGINE from .env
stt = PhoneCallSTT()  # Uses openai_whisper
```

### Example 3: Override .env with Parameter

```bash
# .env
STT_ENGINE=gemini
```

```python
from phone_call_stt import PhoneCallSTT

# Override .env setting
stt = PhoneCallSTT(engine='elevenlabs')  # Uses elevenlabs instead
```

### Example 4: Environment Variable (No .env)

```bash
# Set in shell
export STT_ENGINE=deepgram
export DEEPGRAM_API_KEY=your-key

# Run your app
python your_voice_bot.py
```

```python
# your_voice_bot.py
from phone_call_stt import PhoneCallSTT

stt = PhoneCallSTT()  # Uses deepgram from environment
```

---

## 🔍 How STT_ENGINE is Read

### Priority Order:

1. **Direct parameter** (highest priority)
   ```python
   stt = PhoneCallSTT(engine='deepgram')
   ```

2. **STT_ENGINE environment variable**
   ```bash
   export STT_ENGINE=elevenlabs
   ```

3. **Default value** (lowest priority)
   ```python
   # Defaults to 'elevenlabs' if nothing set
   ```

### Code Flow:

```python
# phone_call_stt.py
def __init__(self, engine: Optional[str] = None):
    self.stt = get_stt_provider(engine)  # Pass None or specific engine
    
# stt_factory.py
def get_stt_provider(engine: Optional[str] = None):
    return STTFactory.create(engine)
    
# stt_factory.py
def create(cls, engine: Optional[str] = None):
    if engine is None:
        engine = os.getenv('STT_ENGINE', 'elevenlabs')  # ✅ Reads here!
    # ... create provider
```

---

## 📊 Provider Selection Guide

### By Priority:

| Priority | Set STT_ENGINE to | Why |
|----------|-------------------|-----|
| **Speed** | `elevenlabs` | 0.68s - fastest |
| **Accuracy** | `openai_whisper` | 95%+ accuracy |
| **Cost** | `gemini` | FREE tier |
| **Arabic** | `elevenlabs` | Excellent + fast |
| **Balance** | `deepgram` | Good all-around |
| **AWS** | `amazon_transcribe` | AWS integration |

### By Use Case:

```bash
# Production voice bot (speed matters)
STT_ENGINE=elevenlabs

# Transcription service (accuracy matters)
STT_ENGINE=openai_whisper

# Development/testing (budget)
STT_ENGINE=gemini

# High-volume real-time (balance)
STT_ENGINE=deepgram

# AWS infrastructure
STT_ENGINE=amazon_transcribe
```

---

## 🧪 Testing Your Configuration

### Test if .env is loaded:

```python
from phone_call_stt import PhoneCallSTT

stt = PhoneCallSTT()
print(f"Using provider: {stt.stt.provider_name}")
# Output: Using provider: elevenlabs_stt
```

### Test with different providers:

```bash
# Test ElevenLabs
STT_ENGINE=elevenlabs python -c "from phone_call_stt import PhoneCallSTT; stt = PhoneCallSTT(); print(stt.stt.provider_name)"

# Test Whisper
STT_ENGINE=openai_whisper python -c "from phone_call_stt import PhoneCallSTT; stt = PhoneCallSTT(); print(stt.stt.provider_name)"

# Test Gemini
STT_ENGINE=gemini python -c "from phone_call_stt import PhoneCallSTT; stt = PhoneCallSTT(); print(stt.stt.provider_name)"
```

---

## ❌ Common Mistakes

### Mistake 1: Wrong Value

```bash
# ❌ Wrong
STT_ENGINE=eleven_labs  # Wrong name!

# ✅ Correct
STT_ENGINE=elevenlabs
```

### Mistake 2: Missing API Key

```bash
# ❌ Set engine but no API key
STT_ENGINE=openai_whisper
# Missing: OPENAI_API_KEY

# ✅ Correct
STT_ENGINE=openai_whisper
OPENAI_API_KEY=sk-proj-your-key
```

### Mistake 3: Case Sensitivity

```bash
# ❌ Wrong case (works but not standard)
STT_ENGINE=ELEVENLABS
STT_ENGINE=ElevenLabs

# ✅ Correct (lowercase)
STT_ENGINE=elevenlabs
```

**Note:** The code does `engine.lower()` so it works anyway, but lowercase is cleaner.

---

## 🔧 Debugging

### Check what's being used:

```python
import os
from dotenv import load_dotenv
from phone_call_stt import PhoneCallSTT

# Load .env
load_dotenv()

# Check what's set
print(f"STT_ENGINE env var: {os.getenv('STT_ENGINE')}")

# Create STT
stt = PhoneCallSTT()
print(f"Using provider: {stt.stt.provider_name}")
```

### List all valid values:

```python
from stt_factory import STTFactory

print("Valid STT_ENGINE values:")
for name in STTFactory.PROVIDERS.keys():
    print(f"  - {name}")
```

Output:
```
Valid STT_ENGINE values:
  - openai_whisper
  - whisper
  - deepgram
  - gemini
  - gemini_2.5_flash
  - elevenlabs
  - elevenlabs_stt
  - amazon_transcribe
  - aws_transcribe
```

### Get recommendations:

```python
from stt_factory import STTFactory

print(f"Fastest: {STTFactory.get_recommended('speed')}")
print(f"Most accurate: {STTFactory.get_recommended('accuracy')}")
print(f"Cheapest: {STTFactory.get_recommended('cost')}")
print(f"Best for Arabic: {STTFactory.get_recommended('arabic')}")
```

---

## 📝 Quick Reference

### .env Template:

```bash
# Choose one provider
STT_ENGINE=elevenlabs

# Add corresponding API key
ELEVENLABS_API_KEY=your-key
```

### Valid Values:

```
elevenlabs         ⚡ Fastest (0.68s)
openai_whisper     🎯 Most accurate (95%+)
deepgram           ⚖️ Balanced (0.9s + 94%+)
gemini             💰 FREE tier
amazon_transcribe  ☁️ AWS
```

### Usage:

```python
from phone_call_stt import PhoneCallSTT

# Reads STT_ENGINE from .env automatically
stt = PhoneCallSTT()

# Or override
stt = PhoneCallSTT(engine='deepgram')
```

---

## ✅ Summary

**Does phone_call_stt.py read from .env?**
- ✅ Yes! It calls `load_dotenv()` and reads `STT_ENGINE`

**Valid STT_ENGINE values:**
- `elevenlabs` (default, fastest)
- `openai_whisper` (most accurate)
- `deepgram` (balanced)
- `gemini` (free)
- `amazon_transcribe` (AWS)
- Plus aliases: `whisper`, `gemini_2.5_flash`, `elevenlabs_stt`, `aws_transcribe`

**Recommendation:**
```bash
STT_ENGINE=elevenlabs
ELEVENLABS_API_KEY=your-key
```

**Ready to use!** 🚀
