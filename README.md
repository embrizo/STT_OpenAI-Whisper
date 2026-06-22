# STT OpenAI-Whisper

A local, offline Speech-to-Text (STT) utility powered by [OpenAI's Whisper](https://github.com/openai/whisper). This tool supports audio file transcription, live microphone recording transcription, and real-time streaming speech recognition with silence detection.

## Features

- **File Transcription**: Transcribe existing audio files (WAV, MP3, M4A, etc.) to plain text (`.txt`), SubRip subtitles (`.srt`), or WebVTT (`.vtt`).
- **Microphone Recording**: Record a specific duration of audio from any connected input device and transcribe it directly.
- **Real-Time Streaming**: Stream and transcribe audio in real time with continuous rolling-buffer transcription and automatic pause/silence detection.
- **Batched Command Helper**: Quick executions using the provided `transcribe.bat` wrapper.
- **Language Detection & Focus**: Automatically detect languages or lock onto specified focus languages (e.g., English and Thai).
- **Flexible Models**: Choose from Whisper's model sizes: `tiny`, `base`, `small`, `medium`, or `large` depending on your CPU/GPU hardware.

---

## Installation & Setup

### 1. Prerequisites
- **Python 3.8 - 3.11**
- **FFmpeg**: Required by Whisper. The scripts will attempt to locate FFmpeg dynamically using `imageio-ffmpeg`. If needed, install it on your system and add it to your PATH.

### 2. Environment Setup
Clone the repository and set up a virtual environment:

```bash
# Clone the repository
git clone https://github.com/embrizo/STT_OpenAI-Whisper.git
cd STT_OpenAI-Whisper

# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# On Windows:
venv\Scripts\activate
# On macOS/Linux:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

---

## Usage

You can run the script directly using `python transcribe.py` or use the Windows helper batch script `transcribe.bat`.

### Command Reference

#### 1. Transcribe an Audio File
```bash
python transcribe.py -f path/to/audio.mp3 -m base -o output.srt -fmt srt
```
- `-f`, `--file`: Path to the input audio file.
- `-m`, `--model`: Whisper model size (`tiny`, `base`, `small`, `medium`, `large`). Defaults to `base`.
- `-o`, `--output`: Save transcription to a file path.
- `-fmt`, `--format`: Output format (`txt`, `srt`, `vtt`). Defaults to `txt`.

#### 2. Record and Transcribe from Microphone
```bash
python transcribe.py -r -d 15 --save-audio my_recording.wav
```
- `-r`, `--record`: Flag to record audio.
- `-d`, `--duration`: Duration of recording in seconds. Defaults to `10`.
- `--save-audio`: Optional path to save the recorded microphone audio.

#### 3. Real-Time Streaming Transcription
Transcribe incoming audio on the fly:
```bash
python transcribe.py -s -m base
```
- `-s`, `--stream`: Continuous streaming transcription.
- Press `Ctrl+C` to stop.

#### 4. List Audio Devices
To identify which audio input device ID to use:
```bash
python transcribe.py --list-devices
```

---

## Real-Time Transcription Script (`realtime.py`)

For focused interval-based streaming transcription with a volume meter (VU meter) and automatic English/Thai priority focus:

```bash
python realtime.py -m base -i 5.0 --focus th,en
```
- `-i`, `--interval`: Listen window length in seconds. Defaults to `5.0`.
- `--focus`: Comma-separated language codes to prioritize during language auto-detection.

---

## Windows Batch Wrapper (`transcribe.bat`)

For Windows users, `transcribe.bat` provides a quick way to launch transcription without manually activating the virtual environment.

- Run file transcription:
  ```cmd
  transcribe.bat -f test.wav
  ```
- Run real-time streaming:
  ```cmd
  transcribe.bat -rt -m base
  ```
