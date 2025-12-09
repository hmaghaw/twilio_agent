#!/usr/bin/env python3
"""
Generate English speech sample for STT testing
"""

import os

def create_english_speech_sample(output_file='english.wav'):
    """Create English speech sample using gTTS"""
    try:
        from gtts import gTTS
        from pydub import AudioSegment
        import tempfile
        
        # English test phrase
        english_text = "Hello, I would like to order a burger and fries please."
        
        print(f"📝 Text: {english_text}")
        print(f"🎤 Generating English speech...")
        
        # Generate speech
        tts = gTTS(text=english_text, lang='en', slow=False)
        
        # Save to temp MP3
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            temp_mp3 = f.name
        
        tts.save(temp_mp3)
        
        # Convert to WAV
        audio = AudioSegment.from_mp3(temp_mp3)
        audio = audio.set_frame_rate(16000).set_channels(1)
        audio.export(output_file, format='wav')
        
        # Cleanup
        os.unlink(temp_mp3)
        
        print(f"✅ Created English speech sample: {output_file}")
        print(f"   Text: '{english_text}'")
        return True
        
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        print("💡 Install with: pip install gtts pydub")
        print("💡 Also need ffmpeg: brew install ffmpeg (Mac) or apt-get install ffmpeg (Linux)")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

if __name__ == '__main__':
    success = create_english_speech_sample('english.wav')
    
    if success:
        print("\n🚀 Now test with:")
        print("   python test_stt.py --provider all --file english.wav")
    else:
        print("\n⚠️  Using test tone instead. For better testing:")
        print("   1. Install: pip install gtts pydub")
        print("   2. Install ffmpeg")
        print("   3. Run this script again")
