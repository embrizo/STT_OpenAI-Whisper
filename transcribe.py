import os
import sys
import argparse
import whisper
import numpy as np
import torch

# Dynamically set up FFmpeg path using imageio-ffmpeg
try:
    import imageio_ffmpeg
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    ffmpeg_dir = os.path.dirname(ffmpeg_path)
    if ffmpeg_dir not in os.environ["PATH"]:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ["PATH"]
except ImportError:
    print("Warning: imageio-ffmpeg is not installed. Whisper might fail if system FFmpeg is not found.", file=sys.stderr)

def format_time(seconds, is_vtt=False):
    """Formats seconds to HH:MM:SS,mmm or HH:MM:SS.mmm"""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    separator = "." if is_vtt else ","
    return f"{hrs:02d}:{mins:02d}:{secs:02d}{separator}{ms:03d}"

def write_srt(segments, file):
    """Writes transcription segments to SRT format"""
    for i, segment in enumerate(segments, start=1):
        start = format_time(segment['start'], is_vtt=False)
        end = format_time(segment['end'], is_vtt=False)
        text = segment['text'].strip()
        file.write(f"{i}\n{start} --> {end}\n{text}\n\n")

def write_vtt(segments, file):
    """Writes transcription segments to VTT format"""
    file.write("WEBVTT\n\n")
    for i, segment in enumerate(segments, start=1):
        start = format_time(segment['start'], is_vtt=True)
        end = format_time(segment['end'], is_vtt=True)
        text = segment['text'].strip()
        file.write(f"{i}\n{start} --> {end}\n{text}\n\n")

def write_txt(segments, file):
    """Writes transcription segments to TXT format"""
    for segment in segments:
        file.write(segment['text'].strip() + "\n")

def list_devices():
    """Lists all available audio input devices"""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        print("\nAvailable Audio Devices:")
        print(f"{'ID':<5} {'Name':<40} {'Inputs':<10} {'Outputs':<10}")
        print("-" * 70)
        for i, dev in enumerate(devices):
            print(f"{i:<5} {dev['name']:<40} {dev['max_input_channels']:<10} {dev['max_output_channels']:<10}")
        print()
    except Exception as e:
        print(f"Error listing devices: {e}", file=sys.stderr)

def record_audio(duration, samplerate=16000, device=None):
    """Records audio from the microphone"""
    try:
        import sounddevice as sd
        import soundfile as sf
    except ImportError:
        print("Error: sounddevice and soundfile libraries are required for recording.", file=sys.stderr)
        sys.exit(1)

    print(f"\nRecording for {duration} seconds...")
    try:
        audio = sd.rec(
            int(duration * samplerate),
            samplerate=samplerate,
            channels=1,
            dtype='float32',
            device=device
        )
        sd.wait()  # Wait for the recording to finish
        print("Recording finished.")
        return audio.flatten()
    except Exception as e:
        print(f"Recording failed: {e}", file=sys.stderr)
        sys.exit(1)

def stream_audio(model, device=None, sample_rate=16000, language=None):
    """Streams audio from microphone and transcribes in real-time"""
    try:
        import sounddevice as sd
    except ImportError:
        print("Error: sounddevice is required for streaming.", file=sys.stderr)
        sys.exit(1)

    import queue
    import torch
    
    audio_queue = queue.Queue()
    fp16 = torch.cuda.is_available()

    def callback(indata, frames, time, status):
        if status:
            print(status, file=sys.stderr)
        audio_queue.put(indata.copy())

    stream = sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        device=device,
        callback=callback
    )

    print("\n--- Real-time Transcription ---")
    print("Listening... Press Ctrl+C to stop.\n")

    audio_blocks = []
    current_length = 0
    silence_threshold = 0.015  # RMS threshold for silence detection
    
    options = {
        "fp16": fp16
    }
    if language:
        options["language"] = language

    with stream:
        while True:
            try:
                # Retrieve audio from queue
                chunk = audio_queue.get(timeout=1.0).flatten()
                audio_blocks.append(chunk)
                current_length += len(chunk)
                
                # Transcribe if we have at least 1 second of audio
                if current_length >= sample_rate * 1.0:
                    audio_data = np.concatenate(audio_blocks)
                    # Check the RMS of the last 1 second to see if user paused speaking
                    last_sec = audio_data[-sample_rate:]
                    rms = np.sqrt(np.mean(last_sec**2))
                    
                    if rms < silence_threshold and len(audio_data) > sample_rate * 2.0:
                        # User paused speaking, transcribe final chunk and reset buffer
                        result = model.transcribe(audio_data, **options)
                        text = result["text"].strip()
                        if text:
                            print(f"\r{text}\033[K")
                        audio_blocks = []
                        current_length = 0
                    else:
                        # Limit the rolling buffer size to 15 seconds to keep transcription fast
                        if len(audio_data) > sample_rate * 15:
                            # Keep only the last 7.5 seconds
                            audio_data = audio_data[-int(sample_rate * 7.5):]
                            audio_blocks = [audio_data]
                            current_length = len(audio_data)
                        
                        result = model.transcribe(audio_data, **options)
                        text = result["text"].strip()
                        print(f"\r{text}\033[K", end="", flush=True)
                        
            except queue.Empty:
                continue
            except KeyboardInterrupt:
                print("\nStopped listening.")
                break
            except Exception as e:
                print(f"\nError during streaming: {e}", file=sys.stderr)
                break

def main():
    parser = argparse.ArgumentParser(description="Local Offline Speech-to-Text using OpenAI Whisper")
    
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-f", "--file", type=str, help="Path to the audio file to transcribe")
    group.add_argument("-r", "--record", action="store_true", help="Record audio from microphone")
    group.add_argument("-s", "--stream", action="store_true", help="Stream audio real-time from microphone")
    group.add_argument("--list-devices", action="store_true", help="List available audio input devices and exit")
 
    parser.add_argument("-d", "--duration", type=float, default=10.0, help="Duration of microphone recording in seconds (default: 10)")
    parser.add_argument("-m", "--model", type=str, default="base", choices=["tiny", "base", "small", "medium", "large"], help="Whisper model size (default: base)")
    parser.add_argument("-l", "--language", type=str, default=None, help="Target language (e.g., 'en', 'th'). Auto-detects if not specified.")
    parser.add_argument("-o", "--output", type=str, default=None, help="Path to save the transcription file")
    parser.add_argument("-fmt", "--format", type=str, default="txt", choices=["txt", "srt", "vtt"], help="Output file format (default: txt)")
    parser.add_argument("--device", type=int, default=None, help="Audio input device ID (optional)")
    parser.add_argument("--save-audio", type=str, default=None, help="Optional WAV file path to save the recorded microphone audio")

    args = parser.parse_args()

    if args.list_devices:
        list_devices()
        return

    # Load the Whisper model
    print(f"Loading Whisper model '{args.model}'... (This may take a moment on first run)")
    try:
        model = whisper.load_model(args.model)
    except Exception as e:
        print(f"Error loading model: {e}", file=sys.stderr)
        sys.exit(1)

    if args.stream:
        stream_audio(model, device=args.device, language=args.language)
        return

    audio_data = None
    if args.record:
        audio_data = record_audio(args.duration, device=args.device)
        
        # Optionally save the recorded audio
        if args.save_audio:
            try:
                import soundfile as sf
                sf.write(args.save_audio, audio_data, 16000)
                print(f"Saved recorded audio to: {args.save_audio}")
            except Exception as e:
                print(f"Failed to save audio file: {e}", file=sys.stderr)
    else:
        if not os.path.exists(args.file):
            print(f"Error: Audio file not found at '{args.file}'", file=sys.stderr)
            sys.exit(1)
        audio_data = args.file

    # Transcribe
    print("Transcribing...")
    options = {
        "fp16": torch.cuda.is_available()
    }
    if args.language:
        options["language"] = args.language

    try:
        result = model.transcribe(audio_data, **options)
    except Exception as e:
        print(f"Transcription failed: {e}", file=sys.stderr)
        sys.exit(1)

    print("\n--- Transcription Result ---")
    print(result["text"].strip())
    print("----------------------------\n")

    # Save transcription if output is requested
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                if args.format == "srt":
                    write_srt(result["segments"], f)
                elif args.format == "vtt":
                    write_vtt(result["segments"], f)
                else:
                    write_txt(result["segments"], f)
            print(f"Saved transcription to: {args.output}")
        except Exception as e:
            print(f"Error saving transcription file: {e}", file=sys.stderr)

if __name__ == "__main__":
    main()

