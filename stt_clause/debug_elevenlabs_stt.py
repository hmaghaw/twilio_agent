#!/usr/bin/env python3
"""
Debug script to find the correct ElevenLabs STT endpoint
Run this to discover which method works
"""

import os
from dotenv import load_dotenv

load_dotenv()

def test_elevenlabs_stt():
    """Test different ElevenLabs STT endpoints"""
    
    try:
        from elevenlabs import ElevenLabs
    except ImportError:
        print("❌ ElevenLabs not installed")
        print("💡 Install: pip install elevenlabs")
        return
    
    api_key = os.getenv('ELEVENLABS_API_KEY')
    if not api_key:
        print("❌ ELEVENLABS_API_KEY not found in .env")
        return
    
    print(f"✅ API Key found: {api_key[:10]}...")
    
    # Initialize client
    try:
        client = ElevenLabs(api_key=api_key)
        print("✅ Client initialized")
    except Exception as e:
        print(f"❌ Failed to initialize client: {e}")
        return
    
    # Check available methods
    print("\n📋 Available methods on client:")
    methods = [attr for attr in dir(client) if not attr.startswith('_')]
    for method in methods[:20]:  # First 20
        print(f"   - {method}")
    print(f"   ... and {len(methods) - 20} more")
    
    # Load test audio
    audio_file = 'arabic.wav'
    if not os.path.exists(audio_file):
        audio_file = 'english.wav'
    
    if not os.path.exists(audio_file):
        print(f"\n❌ No test audio file found (arabic.wav or english.wav)")
        print("💡 Create one with: python test_stt.py --create-sample")
        return
    
    print(f"\n📁 Using audio file: {audio_file}")
    
    with open(audio_file, 'rb') as f:
        audio_data = f.read()
    
    print(f"📊 Audio size: {len(audio_data)} bytes")
    
    # Test Method 1: audio_native
    print("\n" + "="*60)
    print("🧪 Method 1: client.audio_native")
    print("="*60)
    try:
        if hasattr(client, 'audio_native'):
            print("✅ audio_native exists")
            
            # Try to call it
            try:
                response = client.audio_native.create(
                    audio=audio_data,
                    language='en'
                )
                print(f"✅ SUCCESS!")
                print(f"   Response type: {type(response)}")
                print(f"   Response: {response}")
                
                # Try to get text
                if hasattr(response, 'text'):
                    print(f"   📝 Text: {response.text}")
                elif hasattr(response, 'transcript'):
                    print(f"   📝 Transcript: {response.transcript}")
                elif isinstance(response, dict):
                    print(f"   📝 Dict keys: {response.keys()}")
                    
            except Exception as e:
                print(f"❌ Failed to call: {e}")
        else:
            print("⚠️  audio_native doesn't exist")
    except Exception as e:
        print(f"❌ Error: {e}")
    
    # Test Method 2: speech_to_text
    print("\n" + "="*60)
    print("🧪 Method 2: client.speech_to_text")
    print("="*60)
    try:
        if hasattr(client, 'speech_to_text'):
            print("✅ speech_to_text exists")
            
            try:
                response = client.speech_to_text.create(
                    audio=audio_data,
                    language='en'
                )
                print(f"✅ SUCCESS!")
                print(f"   Response type: {type(response)}")
                print(f"   Response: {response}")
                
                if hasattr(response, 'text'):
                    print(f"   📝 Text: {response.text}")
                elif hasattr(response, 'transcript'):
                    print(f"   📝 Transcript: {response.transcript}")
                    
            except Exception as e:
                print(f"❌ Failed to call: {e}")
        else:
            print("⚠️  speech_to_text doesn't exist")
    except Exception as e:
        print(f"❌ Error: {e}")
    
    # Test Method 3: transcribe
    print("\n" + "="*60)
    print("🧪 Method 3: client.transcribe")
    print("="*60)
    try:
        if hasattr(client, 'transcribe'):
            print("✅ transcribe exists")
            
            try:
                response = client.transcribe(
                    audio=audio_data,
                    language='en'
                )
                print(f"✅ SUCCESS!")
                print(f"   Response type: {type(response)}")
                print(f"   Response: {response}")
                
                if hasattr(response, 'text'):
                    print(f"   📝 Text: {response.text}")
                elif hasattr(response, 'transcript'):
                    print(f"   📝 Transcript: {response.transcript}")
                    
            except Exception as e:
                print(f"❌ Failed to call: {e}")
        else:
            print("⚠️  transcribe doesn't exist")
    except Exception as e:
        print(f"❌ Error: {e}")
    
    # Test Method 4: Check docs
    print("\n" + "="*60)
    print("💡 Check ElevenLabs Python SDK")
    print("="*60)
    print("If none of the above worked, check:")
    print("1. https://github.com/elevenlabs/elevenlabs-python")
    print("2. https://elevenlabs.io/docs/api-reference")
    print("3. Run: pip show elevenlabs")
    print("4. Share your working ElevenLabs STT code!")

if __name__ == '__main__':
    print("🔍 ElevenLabs STT Endpoint Finder")
    print("="*60)
    test_elevenlabs_stt()
    print("\n" + "="*60)
    print("✅ Test complete!")
    print("💡 Share the working method and I'll update test_stt.py")
