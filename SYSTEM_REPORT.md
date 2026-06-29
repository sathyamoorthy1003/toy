# ESP32-S3 Voice AI & Media Player System Manual
This manual provides a comprehensive, end-to-end guide to the **ESP32-S3 Voice AI Assistant and Video/Audio Playback System**.

## 1. Project Directory Structure & Codebase Overview
```text
voice-ai-esp32/
├── .firebaserc              # Firebase project configuration mapping
├── firebase.json            # Firebase deployment configuration for functions
├── voice_ai/                # ESP32-S3 Arduino Project Directory
│   └── voice_ai.ino         # Client firmware (WiFi, I2S Mic, I2S Spk, TFT, OLED, SD)
├── voice/                   # Hugging Face Deployment Package (Git Repository)
│   ├── Dockerfile           # Multi-stage image build caching Whisper base.en
│   ├── requirements.txt     # Python backend dependencies
│   ├── server.py            # Flask app (16kHz + 3x Volume Edge TTS)
│   └── README.md            # HF Space configuration frontmatter
├── server/                  # Copy of local/cloud server package
│   ├── Dockerfile           # Server Docker configuration
│   ├── requirements.txt     # Python requirements
│   ├── server.py            # Version with 8kHz TTS output fallback
│   ├── debug_input.wav      # Sample audio file
│   └── uploads/             # Temporary folder
├── functions/               # Firebase Cloud Functions Package
│   ├── main.py              # Cloud Function wrapping Flask + Whisper
│   ├── requirements.txt     # Cloud-specific requirements
│   └── base.en.pt           # Bundled Whisper weights (145 MB)
└── videoConverter/          # Media preparation pipeline
    ├── videoConvert.py      # Conversion script mapping MP4 to MJPEG + WAV
    ├── input_videos/        # Target directory to place original MP4/AVI
    └── output_sd/           # Generated MJPEG & WAV files formatted for SD
```

## 2. Hardware Wiring & Pin Configuration
The ESP32-S3 uses the following pin layout:
* **SSD1306 OLED**: SDA = GPIO 8, SCL = GPIO 9
* **ILI9341 TFT (SPI3)**: CS = GPIO 10, DC = GPIO 7, RST = GPIO 21, MOSI = GPIO 18, SCK = GPIO 19, MISO = GPIO 20
* **MicroSD Card (SPI2)**: CS = GPIO 14, MOSI = GPIO 11, SCK = GPIO 12, MISO = GPIO 13
* **INMP441 Mic (I2S1)**: SD = GPIO 6, WS = GPIO 4, SCK = GPIO 5, L/R = GND
* **MAX98357A Spk (I2S0)**: DIN = GPIO 17, LRC = GPIO 16, BCLK = GPIO 15
* **Button**: GPIO 0

## 3. MicroSD Card Folder Structure & Formats
Ensure the card is formatted as FAT32:
* `/adventure/story.mjpeg` & `/adventure/story.wav`
* `/moral/story.mjpeg` & `/moral/story.wav`
* `/music.wav`, `/story.wav`, `/alarm.wav`
* `/temp_tts.wav` (temporary)

## 4. Libraries & Installation Guide
* **Arduino**: Adafruit ILI9341, Adafruit GFX, Adafruit SSD1306, ArduinoJson, JPEGDEC, ESP32-audioI2S.
* **Python**: pip install flask openai-whisper edge-tts soundfile numpy.
* **System**: Install `ffmpeg` (Linux: `apt-get install -y ffmpeg`).

## 5. API Keys & LLM Cloud Configurations
* **OpenRouter Key**: Configure via environment variable `OPENROUTER_API_KEY` (or configure NVIDIA key via `NVIDIA_API_KEY`).
* **Fallback Chain**: NVIDIA NIM (Llama-3.3/Nemotron) -> OpenRouter (Gemma-4/Llama-3.3/Qwen) -> Hugging Face Serverless (Qwen-2.5/Llama-3.2).

## 6. Backend Server Architecture & Endpoints
* **POST /ask**: Transcribes incoming mono WAV using Whisper, detects video/song requests, reasons using Nvidia NIM/OpenRouter, and returns JSON `{user_text, ai_reply, audio_url, video_url}`. If video is requested, initiates on-the-fly conversion.
* **POST /speak**: Synthesizes text via Edge-TTS (GuyNeural, +40% rate), converts to 16kHz Mono WAV via FFmpeg with 3x volume boost, returns raw WAV stream.
* **GET /download_video**: Serves custom converted 320x240 MJPEG video frames (25 FPS, prepended with 1-byte FPS header, max 30 seconds).
* **GET /download_audio**: Serves custom extracted 22050Hz mono WAV audio track (max 30 seconds).

## 7. Video Converter Pipeline
* **Audio**: `ffmpeg -y -i input -vn -ac 1 -ar 22050 -acodec pcm_s16le output.wav`
* **Video**: `ffmpeg -y -i input -vf scale=320:-2 -c:v mjpeg -q:v 7 -r 25 -an temp.mjpeg`
* **FPS Header**: Script reads `temp.mjpeg` and prepends a single byte `0x19` (25 FPS) at the start of the file.

## 8. Setup & Execution Guide
1. Formats SD card to FAT32, convert media using `videoConvert.py` and place under folders.
2. Compile and upload `voice_ai.ino` to ESP32-S3 (enable PSRAM).
3. Press button to record questions, server transcribes, returns text, client plays response audio or folders.
