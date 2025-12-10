"""
Interruption Tuning Tool
Find the perfect settings for your voice and environment
"""

import asyncio
import time
import numpy as np


async def test_interruption_settings():
    """Interactive tool to tune interruption settings"""
    
    print("🎛️  Interruption Settings Tuning Tool")
    print("="*60)
    print()
    print("This tool helps you find the perfect settings to:")
    print("  ✅ Allow real interruptions (when you speak)")
    print("  ❌ Block false triggers (throat clearing, coughs)")
    print()
    
    try:
        import pyaudio
    except ImportError:
        print("❌ PyAudio not installed. Run: pip install pyaudio")
        return
    
    # Initialize audio
    p = pyaudio.PyAudio()
    
    sample_rate = 16000
    chunk_duration = 0.1
    chunk_size = int(sample_rate * chunk_duration)
    
    # Get microphone
    default_input = p.get_default_input_device_info()
    print(f"🎤 Using: {default_input['name']}")
    print()
    
    stream = p.open(
        format=pyaudio.paInt16,
        channels=1,
        rate=sample_rate,
        input=True,
        frames_per_buffer=chunk_size,
        input_device_index=default_input['index']
    )
    
    print("📊 Testing your voice levels...")
    print("="*60)
    print()
    
    # Test 1: Measure throat clearing
    print("TEST 1: Throat Clearing")
    print("-"*60)
    print("Clear your throat a few times (like *ahem*)")
    print("Press Enter when ready...")
    input()
    
    print("🎤 Recording for 3 seconds... Clear your throat now!")
    
    throat_rms_values = []
    for i in range(30):  # 3 seconds
        data = stream.read(chunk_size, exception_on_overflow=False)
        audio_chunk = np.frombuffer(data, dtype=np.int16)
        rms = np.sqrt(np.mean(np.abs(audio_chunk.astype(np.float32))**2))
        throat_rms_values.append(rms)
        print(f"  RMS: {rms:.2f}", end='\r')
        time.sleep(0.1)
    
    throat_max = max(throat_rms_values)
    throat_avg = sum(throat_rms_values) / len(throat_rms_values)
    
    print(f"\n✅ Throat clearing measured:")
    print(f"   Max RMS: {throat_max:.2f}")
    print(f"   Avg RMS: {throat_avg:.2f}")
    print()
    
    # Test 2: Measure normal speech
    print("TEST 2: Normal Speech")
    print("-"*60)
    print("Speak normally for a few seconds (e.g., 'Wait, I have a question')")
    print("Press Enter when ready...")
    input()
    
    print("🎤 Recording for 3 seconds... Speak now!")
    
    speech_rms_values = []
    for i in range(30):  # 3 seconds
        data = stream.read(chunk_size, exception_on_overflow=False)
        audio_chunk = np.frombuffer(data, dtype=np.int16)
        rms = np.sqrt(np.mean(np.abs(audio_chunk.astype(np.float32))**2))
        speech_rms_values.append(rms)
        print(f"  RMS: {rms:.2f}", end='\r')
        time.sleep(0.1)
    
    speech_max = max(speech_rms_values)
    speech_avg = sum(speech_rms_values) / len(speech_rms_values)
    
    print(f"\n✅ Normal speech measured:")
    print(f"   Max RMS: {speech_max:.2f}")
    print(f"   Avg RMS: {speech_avg:.2f}")
    print()
    
    # Cleanup
    stream.stop_stream()
    stream.close()
    p.terminate()
    
    # Calculate recommendations
    print("="*60)
    print("🎯 RECOMMENDED SETTINGS:")
    print("="*60)
    print()
    
    # Threshold should be between throat clearing and speech
    recommended_threshold = int((throat_max + speech_avg) / 2)
    recommended_threshold = max(600, min(1200, recommended_threshold))  # Clamp to reasonable range
    
    print(f"interruption_threshold={recommended_threshold}")
    print(f"  (Between throat max {throat_max:.0f} and speech avg {speech_avg:.0f})")
    print()
    
    # Duration based on throat clearing pattern
    if throat_max > speech_avg * 0.8:
        # Throat clearing is loud - need sustained check
        print(f"interruption_min_duration=0.5")
        print(f"interruption_sustained_threshold=3")
        print(f"  (Your throat clearing is loud - using sustained check)")
    else:
        # Throat clearing is quiet - can be more lenient
        print(f"interruption_min_duration=0.4")
        print(f"interruption_sustained_threshold=2")
        print(f"  (Your throat clearing is quiet - can be more lenient)")
    
    print()
    print(f"interruption_grace_period=0.4")
    print(f"  (Standard - adjust if needed)")
    print()
    
    # Summary
    print("="*60)
    print("💡 HOW TO USE:")
    print("="*60)
    print()
    print("Update your code with these settings:")
    print()
    print("await stt.stream_from_microphone(")
    print("    conversation=conversation,")
    print("    language='en-US',")
    print(f"    interruption_threshold={recommended_threshold},")
    
    if throat_max > speech_avg * 0.8:
        print(f"    interruption_min_duration=0.5,")
        print(f"    interruption_sustained_threshold=3,")
    else:
        print(f"    interruption_min_duration=0.4,")
        print(f"    interruption_sustained_threshold=2,")
    
    print(f"    interruption_grace_period=0.4")
    print(")")
    print()
    
    # Additional tips
    print("="*60)
    print("💡 TIPS:")
    print("="*60)
    print()
    
    if recommended_threshold < 650:
        print("⚠️  Threshold is low - you may get false interruptions")
        print("   → Try increasing to 700-800")
    elif recommended_threshold > 1100:
        print("⚠️  Threshold is high - interruptions may not work")
        print("   → Try decreasing to 800-1000")
    else:
        print("✅ Threshold looks good!")
    
    print()
    
    if speech_avg < 500:
        print("⚠️  Your speech is quiet - speak louder or move mic closer")
    
    print()


async def test_live_monitoring():
    """Live RMS monitoring to see what threshold you need"""
    
    print("📊 Live RMS Monitoring")
    print("="*60)
    print("Shows real-time RMS values so you can find the right threshold")
    print()
    
    try:
        import pyaudio
    except ImportError:
        print("❌ PyAudio not installed")
        return
    
    p = pyaudio.PyAudio()
    
    sample_rate = 16000
    chunk_size = int(sample_rate * 0.1)
    
    stream = p.open(
        format=pyaudio.paInt16,
        channels=1,
        rate=sample_rate,
        input=True,
        frames_per_buffer=chunk_size
    )
    
    print("Current thresholds:")
    print("  Normal speech: 300")
    print("  Interruption: 700")
    print()
    print("🎤 Monitoring... (Press Ctrl+C to stop)")
    print()
    print("Try:")
    print("  1. Clear your throat - see the RMS value")
    print("  2. Say 'Wait!' - see the RMS value")
    print("  3. Find a threshold between them")
    print()
    
    try:
        while True:
            data = stream.read(chunk_size, exception_on_overflow=False)
            audio_chunk = np.frombuffer(data, dtype=np.int16)
            rms = np.sqrt(np.mean(np.abs(audio_chunk.astype(np.float32))**2))
            
            # Visual bar
            bar_length = int(rms / 50)
            bar = "█" * bar_length
            
            # Color coding
            if rms < 300:
                status = "🔇 Silence  "
            elif rms < 700:
                status = "🗣️  Speech   "
            else:
                status = "🔊 INTERRUPT"
            
            print(f"{status} RMS: {rms:6.1f} {bar}                    ", end='\r')
            
            await asyncio.sleep(0.05)
            
    except KeyboardInterrupt:
        print("\n\n⏹️  Monitoring stopped")
    
    stream.stop_stream()
    stream.close()
    p.terminate()


if __name__ == '__main__':
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] == '--monitor':
        asyncio.run(test_live_monitoring())
    else:
        asyncio.run(test_interruption_settings())
        print()
        print("💡 Want live RMS monitoring?")
        print("   Run: python tune_interruption.py --monitor")
