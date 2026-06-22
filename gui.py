import os
import sys
import queue
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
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

import sounddevice as sd
import whisper

# Audio configuration
SAMPLE_RATE = 16000
BLOCK_SIZE = 4000  # 0.25 seconds of audio per block at 16kHz

def get_resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

class STTApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Real-Time Speech-to-Text")
        self.root.geometry("800x600")
        self.root.minsize(600, 400)
        
        # Set Window Icon
        try:
            icon_path = get_resource_path("logo.ico")
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception:
            pass
        
        # Concurrency
        self.audio_queue = queue.Queue()
        self.gui_queue = queue.Queue()
        self.is_running = False
        self.thread = None
        self.stream = None
        
        self.setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.process_gui_queue()
        
    def on_closing(self):
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        self.root.destroy()        
    def setup_ui(self):
        # Configure grid
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        
        # --- Left Panel (Settings) ---
        settings_frame = ttk.LabelFrame(self.root, text="Settings", padding="10")
        settings_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        # Model Selection
        ttk.Label(settings_frame, text="Model:").grid(row=0, column=0, sticky="w", pady=(0, 5))
        self.model_var = tk.StringVar(value="tiny")
        self.model_cb = ttk.Combobox(settings_frame, textvariable=self.model_var, state="readonly", width=15)
        self.model_cb['values'] = ("tiny", "base", "small", "medium", "large")
        self.model_cb.grid(row=0, column=1, sticky="ew", pady=(0, 5))
        
        # Interval Setting
        ttk.Label(settings_frame, text="Interval (sec):").grid(row=1, column=0, sticky="w", pady=5)
        self.interval_var = tk.DoubleVar(value=5.0)
        self.interval_spin = ttk.Spinbox(settings_frame, from_=2.0, to=30.0, increment=1.0, textvariable=self.interval_var, width=13)
        self.interval_spin.grid(row=1, column=1, sticky="ew", pady=5)
        
        # Device Selection
        ttk.Label(settings_frame, text="Input Device:").grid(row=2, column=0, sticky="w", pady=5)
        self.device_var = tk.StringVar()
        self.device_cb = ttk.Combobox(settings_frame, textvariable=self.device_var, state="readonly", width=15)
        self.populate_devices()
        self.device_cb.grid(row=2, column=1, sticky="ew", pady=5)
        
        # Focus Languages
        ttk.Label(settings_frame, text="Focus Languages:").grid(row=3, column=0, columnspan=2, sticky="w", pady=(15, 5))
        
        self.lang_vars = {
            "en": tk.BooleanVar(value=True),
            "th": tk.BooleanVar(value=True),
            "ja": tk.BooleanVar(value=False),
            "zh": tk.BooleanVar(value=False)
        }
        
        lang_frame = ttk.Frame(settings_frame)
        lang_frame.grid(row=4, column=0, columnspan=2, sticky="w")
        
        ttk.Checkbutton(lang_frame, text="English", variable=self.lang_vars["en"]).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(lang_frame, text="Thai", variable=self.lang_vars["th"]).grid(row=0, column=1, sticky="w", padx=(10, 0))
        ttk.Checkbutton(lang_frame, text="Japanese", variable=self.lang_vars["ja"]).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(lang_frame, text="Chinese", variable=self.lang_vars["zh"]).grid(row=1, column=1, sticky="w", padx=(10, 0))
        
        # Control Buttons
        self.btn_start = ttk.Button(settings_frame, text="Start Recording", command=self.start_transcription)
        self.btn_start.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(20, 5))
        
        self.btn_stop = ttk.Button(settings_frame, text="Stop Recording", command=self.stop_transcription, state="disabled")
        self.btn_stop.grid(row=6, column=0, columnspan=2, sticky="ew", pady=5)
        
        # Status Label
        self.status_var = tk.StringVar(value="Status: Idle")
        self.status_label = ttk.Label(settings_frame, textvariable=self.status_var, foreground="gray")
        self.status_label.grid(row=7, column=0, columnspan=2, sticky="w", pady=(20, 0))
        
        # --- Right Panel (Output) ---
        output_frame = ttk.LabelFrame(self.root, text="Transcription Output", padding="10")
        output_frame.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        output_frame.columnconfigure(0, weight=1)
        output_frame.rowconfigure(0, weight=1)
        
        self.text_area = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, font=("Consolas", 11))
        self.text_area.grid(row=0, column=0, sticky="nsew", columnspan=3)
        
        # Action Buttons for Output
        btn_frame = ttk.Frame(output_frame)
        btn_frame.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        
        ttk.Button(btn_frame, text="Clear", command=self.clear_text).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="Copy", command=self.copy_text).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="Save", command=self.save_text).pack(side=tk.LEFT)
        
        # Temporary status bar for text area
        self.live_status_var = tk.StringVar(value="")
        self.live_status_label = ttk.Label(btn_frame, textvariable=self.live_status_var, font=("Consolas", 10))
        self.live_status_label.pack(side=tk.RIGHT)

    def clear_text(self):
        self.text_area.delete('1.0', tk.END)
        
    def copy_text(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.text_area.get('1.0', tk.END))
        messagebox.showinfo("Copied", "Transcription copied to clipboard!")
        
    def save_text(self):
        from tkinter import filedialog
        file_path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text files", "*.txt")])
        if file_path:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(self.text_area.get('1.0', tk.END))
            messagebox.showinfo("Saved", f"Saved to {file_path}")

    def populate_devices(self):
        try:
            devices = sd.query_devices()
            input_devices = []
            default_in = sd.default.device[0]
            default_name = ""
            for i, dev in enumerate(devices):
                if dev['max_input_channels'] > 0:
                    name = f"{i}: {dev['name']}"
                    input_devices.append(name)
                    if i == default_in:
                        default_name = name
            self.device_cb['values'] = input_devices
            if default_name:
                self.device_var.set(default_name)
            elif input_devices:
                self.device_cb.current(0)
        except Exception as e:
            self.device_cb['values'] = [f"Error: {e}"]
            self.device_cb.current(0)

    def append_text(self, text):
        self.text_area.insert(tk.END, text + "\n")
        self.text_area.see(tk.END)

    def process_gui_queue(self):
        try:
            while True:
                msg = self.gui_queue.get_nowait()
                msg_type = msg.get("type")
                if msg_type == "text":
                    self.append_text(msg["content"])
                elif msg_type == "live_status":
                    self.live_status_var.set(msg["content"])
                elif msg_type == "status":
                    self.status_var.set(msg["content"])
                elif msg_type == "error":
                    messagebox.showerror("Error", msg["content"])
                    self.stop_transcription()
                elif msg_type == "stopped":
                    self.reset_ui()
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self.process_gui_queue)

    def audio_callback(self, indata, frames, time, status):
        if status:
            self.gui_queue.put({"type": "live_status", "content": f"Audio Warning: {status}"})
        self.audio_queue.put(indata.copy())

    def start_transcription(self):
        self.is_running = True
        self.btn_start.config(state="disabled")
        self.model_cb.config(state="disabled")
        self.interval_spin.config(state="disabled")
        self.device_cb.config(state="disabled")
        
        self.btn_stop.config(state="normal")
        self.status_var.set("Status: Loading model...")
        self.status_label.config(foreground="blue")
        
        # Get settings
        model_name = self.model_var.get()
        interval = self.interval_var.get()
        device_str = self.device_var.get()
        device_id = int(device_str.split(":")[0]) if ":" in device_str else None
        
        focus_langs = []
        for lang, var in self.lang_vars.items():
            if var.get():
                focus_langs.append(lang)
                
        # Start background thread
        self.thread = threading.Thread(
            target=self.transcription_loop, 
            args=(model_name, interval, device_id, focus_langs),
            daemon=True
        )
        self.thread.start()

    def stop_transcription(self):
        self.is_running = False
        self.btn_stop.config(state="disabled")
        self.status_var.set("Status: Stopping...")
        self.status_label.config(foreground="orange")

    def reset_ui(self):
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        self.model_cb.config(state="readonly")
        self.interval_spin.config(state="normal")
        self.device_cb.config(state="readonly")
        self.status_var.set("Status: Idle")
        self.status_label.config(foreground="gray")
        self.live_status_var.set("")

    def transcription_loop(self, model_name, interval, device_id, focus_langs):
        try:
            model = whisper.load_model(model_name)
        except Exception as e:
            self.gui_queue.put({"type": "error", "content": f"Failed to load model: {e}"})
            return

        self.gui_queue.put({"type": "status", "content": "Status: Listening"})
        
        blocks_needed = int((interval * SAMPLE_RATE) / BLOCK_SIZE)
        
        try:
            self.stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                blocksize=BLOCK_SIZE,
                device=device_id,
                channels=1,
                dtype='float32',
                callback=self.audio_callback
            )
            
            with self.stream:
                while self.is_running:
                    while True:
                        try:
                            self.audio_queue.get_nowait()
                        except queue.Empty:
                            break

                    audio_blocks = []
                    
                    while len(audio_blocks) < blocks_needed and self.is_running:
                        try:
                            block = self.audio_queue.get(timeout=0.5)
                            audio_blocks.append(block)
                            
                            current_duration = (len(audio_blocks) * BLOCK_SIZE) / SAMPLE_RATE
                            percent = len(audio_blocks) / blocks_needed
                            p_bars = int(percent * 20)
                            progress = "=" * p_bars + "-" * (20 - p_bars)
                            
                            self.gui_queue.put({
                                "type": "live_status", 
                                "content": f"Recording [{progress}] {current_duration:.1f}s / {interval:.1f}s"
                            })
                        except queue.Empty:
                            continue
                            
                    if not self.is_running:
                        break

                    self.gui_queue.put({"type": "live_status", "content": "Processing transcription..."})
                    audio_data = np.concatenate(audio_blocks).flatten()
                    
                    # Language Focus Logic
                    options = {"fp16": False}
                    detected_lang = None
                    
                    if focus_langs:
                        try:
                            audio_padded = whisper.pad_or_trim(audio_data)
                            n_mels = getattr(model.dims, 'n_mels', 80)
                            mel = whisper.log_mel_spectrogram(audio_padded, n_mels=n_mels).to(model.device)
                            _, probs = model.detect_language(mel)
                            
                            best_lang = None
                            best_prob = -1
                            for lang in focus_langs:
                                prob = probs.get(lang, 0.0)
                                if prob > best_prob:
                                    best_prob = prob
                                    best_lang = lang
                            
                            if best_lang:
                                detected_lang = best_lang
                                options["language"] = best_lang
                        except Exception:
                            pass

                    try:
                        result = model.transcribe(audio_data, **options)
                        text = result["text"].strip()
                        lang_label = f" ({detected_lang})" if detected_lang else ""
                        
                        if text:
                            self.gui_queue.put({"type": "text", "content": f"[Speech{lang_label}]: {text}"})
                    except Exception as e:
                        self.gui_queue.put({"type": "text", "content": f"[Error transcribing]: {e}"})

        except Exception as e:
            self.gui_queue.put({"type": "error", "content": f"Audio stream error: {e}"})
            
        finally:
            self.gui_queue.put({"type": "stopped"})

def main():
    root = tk.Tk()
    app = STTApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
