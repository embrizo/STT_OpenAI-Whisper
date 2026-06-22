import os
import sys
import queue
import argparse
import whisper
import numpy as np

# Suppress warnings
import warnings
warnings.filterwarnings("ignore", category=UserWarning)

# Ensure UTF-8 output encoding for Windows command prompts
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# Dynamically set up FFmpeg path using imageio-ffmpeg
try:
    import imageio_ffmpeg
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    ffmpeg_dir = os.path.dirname(ffmpeg_path)
    if ffmpeg_dir not in os.environ["PATH"]:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ["PATH"]
except ImportError:
    pass

# Audio configuration
SAMPLE_RATE = 16000
BLOCK_SIZE = 4000  # 0.25 seconds of audio per block at 16kHz

# Thread-safe queue to pass audio blocks from callback to main loop
audio_queue = queue.Queue()

def audio_callback(indata, frames, time, status):
    """Callback function called by sounddevice for each new audio block"""
    if status:
        print(f"Status warning: {status}", file=sys.stderr)
    audio_queue.put(indata.copy())

def get_progress_bar(current, total, rms):
    """Generates a text-based progress bar and VU meter"""
    percent = current / total
    bars = int(percent * 10)
    progress = "=" * bars + "-" * (10 - bars)
    
    # Map RMS volume (0.0 to 0.05) to 5 levels
    vol_bars = int(min(rms / 0.05, 1.0) * 5)
    vol_meter = "!" * vol_bars + "." * (5 - vol_bars if 5 - vol_bars > 0 else 0)
    
    return f"[{progress}] [Vol: {vol_meter}]"


def main():
    parser = argparse.ArgumentParser(description="Interval-based Real-Time Speech-to-Text using OpenAI Whisper")
    parser.add_argument("-m", "--model", type=str, default="base", choices=["tiny", "base", "small", "medium", "large"], help="Whisper model size (default: tiny)")
    parser.add_argument("-l", "--language", type=str, default=None, help="Target language (e.g., 'en', 'th'). Auto-detects if not specified.")
    parser.add_argument("-i", "--interval", type=float, default=5.0, help="Listen interval duration in seconds (default: 5.0)")
    parser.add_argument("--device", type=int, default=None, help="Audio input device ID (optional)")
    parser.add_argument("--focus", type=str, default="th,en", help="Comma-separated language codes to focus on (default: 'th,en')")

    args = parser.parse_args()

    # Import sounddevice
    try:
        import sounddevice as sd
    except ImportError:
        print("Error: sounddevice is required. Install it using pip.", file=sys.stderr)
        sys.exit(1)

    print(f"Loading Whisper model '{args.model}'... (This may take a moment)")
    try:
        model = whisper.load_model(args.model)
    except Exception as e:
        print(f"Error loading model: {e}", file=sys.stderr)
        sys.exit(1)

    print("\n" + "=" * 55)
    print(f"  Real-time Speech-to-Text Loop Started ({args.interval}s cycles)!")
    print("  Speak into your microphone...")
    print("  Press Ctrl+C to stop.")
    print("=" * 55 + "\n")

    # Options for transcription
    transcribe_options = {
        "fp16": False,  # CPU execution doesn't support fp16
    }
    if args.language:
        transcribe_options["language"] = args.language

    # Calculate number of blocks required for the target interval
    blocks_needed = int((args.interval * SAMPLE_RATE) / BLOCK_SIZE)

    try:
        # Start sounddevice input stream
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            blocksize=BLOCK_SIZE,
            device=args.device,
            channels=1,
            dtype='float32',
            callback=audio_callback
        )
        
        with stream:
            while True:
                # Clear queue before starting a new listening block
                while not audio_queue.empty():
                    audio_queue.get()

                audio_blocks = []
                
                # Gather audio blocks for the duration of the interval
                while len(audio_blocks) < blocks_needed:
                    try:
                        # Wait for block with timeout
                        block = audio_queue.get(timeout=1.0)
                        audio_blocks.append(block)
                        
                        # Calculate current duration and volume level
                        current_duration = (len(audio_blocks) * BLOCK_SIZE) / SAMPLE_RATE
                        rms = np.sqrt(np.mean(block**2))
                        
                        # Render progress bar
                        percent = len(audio_blocks) / blocks_needed
                        p_bars = int(percent * 10)
                        progress = "=" * p_bars + "-" * (10 - p_bars)
                        vol_bars = int(min(rms / 0.05, 1.0) * 5)
                        vol_meter = "!" * vol_bars + "." * (5 - vol_bars)
                        
                        sys.stdout.write(f"\r\033[KListening... [{progress}] [Vol: {vol_meter}] {current_duration:.1f}s / {args.interval:.1f}s")
                        sys.stdout.flush()
                    except queue.Empty:
                        continue
                
                # 5 seconds recorded. Convert and process transcription
                sys.stdout.write(f"\r\033[KProcessing transcription...")
                sys.stdout.flush()
                
                audio_data = np.concatenate(audio_blocks).flatten()
                
                # Determine target language using restricted detection
                current_transcribe_options = transcribe_options.copy()
                detected_lang = args.language
                
                if not args.language and args.focus:
                    try:
                        audio_padded = whisper.pad_or_trim(audio_data)
                        mel = whisper.log_mel_spectrogram(audio_padded).to(model.device)
                        _, probs = model.detect_language(mel)
                        
                        focus_langs = [lang.strip().lower() for lang in args.focus.split(",")]
                        best_lang = None
                        best_prob = -1
                        for lang in focus_langs:
                            prob = probs.get(lang, 0.0)
                            if prob > best_prob:
                                best_prob = prob
                                best_lang = lang
                        
                        if best_lang:
                            detected_lang = best_lang
                            current_transcribe_options["language"] = best_lang
                    except Exception:
                        pass
                
                try:
                    result = model.transcribe(audio_data, **current_transcribe_options)
                    text = result["text"].strip()
                    lang_label = f" ({detected_lang})" if detected_lang else ""
                    if text:
                        sys.stdout.write(f"\r\033[K[Speech{lang_label}]: {text}\n")
                    else:
                        sys.stdout.write(f"\r\033[K[Speech{lang_label}]: (No speech detected)\n")
                    sys.stdout.flush()
                except Exception as e:
                    sys.stdout.write(f"\r\033[K[Error transcribing]: {e}\n")
                    sys.stdout.flush()
                
    except KeyboardInterrupt:
        print("\n\nReal-time Speech-to-Text loop stopped.")
    except Exception as e:
        print(f"\nStream error: {e}", file=sys.stderr)

if __name__ == "__main__":
    main()
