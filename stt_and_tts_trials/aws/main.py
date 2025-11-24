import asyncio
from speach_engine import SpeechEngine

engine = SpeechEngine(region_name="us-east-1")

voices = engine.list_voices()
txt = "Hi, This is hany Thank you"
txt = "السلام عليكم . كيف حالك يا هاني"
engine.text_to_speech(txt,voice_id="Zayd", language_code="ar-AE")
#asyncio.run(engine.speech_to_text("sample_audio.wav"))
