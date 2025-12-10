"""
Simple TTS - Interactive Voice Synthesis
Speak any text directly through your speakers!
"""

import asyncio
import os
from tts_factory import get_tts_provider


def play_audio(audio_bytes: bytes):
    """
    Play audio through speakers

    Args:
        audio_bytes: Audio data to play
    """
    try:
        from pydub import AudioSegment
        from pydub.playback import play
        import io

        # Load audio from bytes
        audio = AudioSegment.from_file(io.BytesIO(audio_bytes), format="mp3")

        # Play
        print("🔊 Playing audio...")
        play(audio)
        print("✅ Playback complete")

    except ImportError:
        print("❌ pydub not installed. Run: pip install pydub")
        print("💡 Also need ffmpeg:")
        print("   - Mac: brew install ffmpeg")
        print("   - Linux: sudo apt-get install ffmpeg")
        print("   - Windows: Download from https://ffmpeg.org/")
    except Exception as e:
        print(f"❌ Playback error: {e}")


async def speak(text: str, language: str = 'en-US', save_file: bool = False):
    """
    Speak text through speakers

    Args:
        text: Text to speak
        language: Language code (en-US, ar-SA, etc.)
        save_file: Whether to save audio file for debugging

    Example:
        await speak("Hello world!")
    """
    # Get TTS provider (uses TTS_ENGINE from .env)
    tts = get_tts_provider()

    print(f"🎤 Provider: {tts.provider_name}")
    print(f"📝 Text: {text}")
    print(f"🌍 Language: {language}")
    print()

    # Synthesize to bytes
    print("⏳ Synthesizing...")
    audio_bytes = await tts.synthesize(
        text=text,
        language=language
    )

    print(f"✅ Synthesized {len(audio_bytes)} bytes")

    # Save file if debugging
    if save_file:
        debug_file = 'debug_output.mp3'
        with open(debug_file, 'wb') as f:
            f.write(audio_bytes)
        print(f"💾 Saved to: {debug_file}")

    # Play audio
    play_audio(audio_bytes)


async def interactive_mode():
    """
    Interactive mode - user types text and hears it spoken
    """
    print("🎤 Interactive TTS Mode")
    print("="*60)
    print("Type text and press Enter to hear it spoken!")
    print("Commands:")
    print("  - Type 'quit' or 'exit' to stop")
    print("  - Type 'ar:' before text for Arabic (e.g., 'ar:مرحبا')")
    print("  - Type 'save:' before text to save file (e.g., 'save:Hello')")
    print("="*60)
    print()

    # Get TTS provider once
    tts = get_tts_provider()
    print(f"✅ Using: {tts.provider_name}")
    print()

    while True:
        try:
            # Get user input
            user_input = input("💬 Enter text to speak: ").strip()

            # Check for exit
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 Goodbye!")
                break

            if not user_input:
                continue

            # Parse command
            language = 'en-US'
            save_file = False
            text = user_input

            # Check for Arabic prefix
            if user_input.startswith('ar:'):
                language = 'ar-SA'
                text = user_input[3:].strip()

            # Check for save prefix
            if text.startswith('save:'):
                save_file = True
                text = text[5:].strip()

            if not text:
                print("⚠️  No text entered")
                continue

            print()
            print(f"🌍 Language: {language}")

            # Synthesize
            print("⏳ Synthesizing...")
            audio_bytes = await tts.synthesize(
                text=text,
                language=language
            )

            print(f"✅ Synthesized {len(audio_bytes)} bytes")

            # Save file if requested
            if save_file:
                debug_file = 'debug_output.mp3'
                with open(debug_file, 'wb') as f:
                    f.write(audio_bytes)
                print(f"💾 Saved to: {debug_file}")

            # Play audio
            play_audio(audio_bytes)
            print()

        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")
            print()


async def demo_mode():
    """
    Demo mode - plays examples
    """
    print("🎤 TTS Demo Mode")
    print("="*60)
    print()

    # Example 1: English
    print("Example 1: English")
    print("-" * 60)
    await speak(
        text="Hello! Welcome to the interactive text to speech system.",
        language='en-US',
        save_file=False  # Don't save by default
    )
    print()

    # Example 2: Arabic
    print("Example 2: Arabic")
    print("-" * 60)
    await speak(
        text="مرحبا! أهلا بك في نظام تحويل النص إلى كلام.",
        language='ar-SA',
        save_file=False
    )
    print()

    print("✅ Demo complete!")


async def main():
    """Main entry point"""

    import sys

    # Check command line arguments
    if len(sys.argv) > 1:
        if sys.argv[1] == '--demo':
            # Demo mode
            await demo_mode()
        elif sys.argv[1] == '--text':
            # Speak provided text
            if len(sys.argv) > 2:
                text = ' '.join(sys.argv[2:])

                # Check for language prefix
                language = 'en-US'
                save_file = False

                if text.startswith('ar:'):
                    language = 'ar-SA'
                    text = text[3:].strip()

                if text.startswith('save:'):
                    save_file = True
                    text = text[5:].strip()

                await speak(text, language, save_file)
            else:
                print("Usage: python simple_tts.py --text <your text here>")
        else:
            print("Unknown option. Use --demo, --text, or no arguments for interactive mode")
    else:
        # Interactive mode (default)
        await interactive_mode()


if __name__ == '__main__':
    # Run it!
    asyncio.run(main())