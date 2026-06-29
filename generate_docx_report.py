import os
import sys
import subprocess

def install_and_generate():
    print("Step 1: Attempting to install 'python-docx'...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "python-docx"])
        print("[OK] 'python-docx' installed successfully.")
    except Exception as e:
        print(f"[WARN] Failed to install 'python-docx' via pip: {e}")
        print("We will write a fallback markdown file, but let's try to run anyway if already installed.")

    try:
        import docx
        from docx.shared import Inches, Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
        from docx.oxml import OxmlElement, parse_xml
        from docx.oxml.ns import nsdecls, qn
        print("[OK] docx module imported successfully.")
    except ImportError:
        print("[ERROR] docx module not available. Generating markdown manual only.")
        write_markdown_fallback()
        return

    # Create document
    doc = docx.Document()

    # Page Margins
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Styles setup
    style_normal = doc.styles['Normal']
    font = style_normal.font
    font.name = 'Calibri'
    font.size = Pt(11)
    font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    # Color constants
    NAVY = RGBColor(0x1B, 0x36, 0x5D)
    TEAL = RGBColor(0x00, 0x80, 0x80)
    DARK_GRAY = RGBColor(0x55, 0x55, 0x55)

    def set_cell_background(cell, color_hex):
        shading_elm = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
        cell._tc.get_or_add_tcPr().append(shading_elm)

    def set_cell_margins(cell, top=100, bottom=100, left=150, right=150):
        tcPr = cell._tc.get_or_add_tcPr()
        tcMar = OxmlElement('w:tcMar')
        for margin, val in [('w:top', top), ('w:bottom', bottom), ('w:left', left), ('w:right', right)]:
            node = OxmlElement(margin)
            node.set(qn('w:w'), str(val))
            node.set(qn('w:type'), 'dxa')
            tcMar.append(node)
        tcPr.append(tcMar)

    def set_cell_borders(cell):
        tcPr = cell._tc.get_or_add_tcPr()
        tcBorders = OxmlElement('w:tcBorders')
        for border_name in ['top', 'left', 'bottom', 'right']:
            border = OxmlElement(f'w:{border_name}')
            border.set(qn('w:val'), 'single')
            border.set(qn('w:sz'), '4')
            border.set(qn('w:space'), '0')
            border.set(qn('w:color'), 'D3D3D3')
            tcBorders.append(border)
        tcPr.append(tcBorders)

    def add_heading(text, level, color, size_pt):
        h = doc.add_heading(text, level=level)
        h.paragraph_format.space_before = Pt(12)
        h.paragraph_format.space_after = Pt(4)
        run = h.runs[0]
        run.font.name = 'Calibri'
        run.font.size = Pt(size_pt)
        run.font.bold = True
        run.font.color.rgb = color
        return h

    # Title
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(24)
    title.paragraph_format.space_after = Pt(12)
    run_title = title.add_run("ESP32-S3 Voice AI & Media Player\n")
    run_title.font.size = Pt(26)
    run_title.font.bold = True
    run_title.font.color.rgb = NAVY

    run_subtitle = title.add_run("End-to-End System Manual (A to Z Technical Report)")
    run_subtitle.font.size = Pt(16)
    run_subtitle.font.italic = True
    run_subtitle.font.color.rgb = TEAL

    # Divider
    p_div = doc.add_paragraph()
    p_div.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_div = p_div.add_run("__________________________________________________________________")
    run_div.font.color.rgb = DARK_GRAY

    # Document Metadata
    p_meta = doc.add_paragraph()
    p_meta.paragraph_format.space_after = Pt(24)
    p_meta.add_run("Author: ").bold = True
    p_meta.add_run("Antigravity Pair Programmer\n")
    p_meta.add_run("Status: ").bold = True
    p_meta.add_run("System Verified & Deployed\n")
    p_meta.add_run("Target Hardware: ").bold = True
    p_meta.add_run("ESP32-S3 Dev Module, INMP441, MAX98357A, ILI9341 TFT, SSD1306 OLED\n")
    p_meta.add_run("Target Backend: ").bold = True
    p_meta.add_run("Hugging Face Spaces (Docker) / Firebase Cloud Functions (Python)")

    # 1. Project Directory Structure
    add_heading("1. Project Directory Structure & Codebase Overview", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "Below is the exact folder structure of the project workspace. The project is split into the ESP32-S3 firmware client, "
        "a Flask server backend deployable on Hugging Face Spaces (via Docker) or Firebase Cloud Functions, and a desktop Python utility "
        "to convert MP4/AVI videos into ESP32-compatible MJPEG and WAV tracks."
    )

    code_p = doc.add_paragraph()
    code_p.paragraph_format.left_indent = Inches(0.2)
    code_run = code_p.add_run(
        "voice-ai-esp32/\n"
        "├── .firebaserc              # Firebase project configuration mapping\n"
        "├── firebase.json            # Firebase deployment configuration for functions\n"
        "├── voice_ai/                # ESP32-S3 Arduino Project Directory\n"
        "│   └── voice_ai.ino         # Client firmware (WiFi, I2S Mic, I2S Spk, TFT, OLED, SD)\n"
        "├── voice/                   # Hugging Face Deployment Package (Git Repository)\n"
        "│   ├── Dockerfile           # Multi-stage image build caching Whisper base.en\n"
        "│   ├── requirements.txt     # Python backend dependencies (flask, whisper, edge-tts, etc.)\n"
        "│   ├── server.py            # Flask app (Whisper STT, OpenRouter LLM, 16kHz + 3x Volume Edge TTS)\n"
        "│   └── README.md            # HF Space configuration frontmatter and instructions\n"
        "├── server/                  # Copy of local/cloud server package\n"
        "│   ├── Dockerfile           # Server Docker configuration\n"
        "│   ├── requirements.txt     # Python requirements\n"
        "│   ├── server.py            # Version with 8kHz TTS output fallback\n"
        "│   ├── debug_input.wav      # Sample audio file for backend endpoint testing\n"
        "│   └── uploads/             # Temporary folder for file uploads\n"
        "├── functions/               # Firebase Cloud Functions Package\n"
        "│   ├── main.py              # Cloud Function wrapping Flask + Whisper from local model path\n"
        "│   ├── requirements.txt     # Cloud-specific requirements (firebase-functions, firebase-admin)\n"
        "│   └── base.en.pt           # Bundled Whisper weights (145 MB) to bypass warm-up downloads\n"
        "└── videoConverter/          # Media preparation pipeline\n"
        "    ├── videoConvert.py      # Conversion script mapping MP4 to MJPEG + WAV with 25 FPS header\n"
        "    ├── input_videos/        # Target directory to place original MP4/AVI files\n"
        "    └── output_sd/           # Generated MJPEG & WAV files formatted for FAT32 MicroSD card\n"
    )
    code_run.font.name = 'Courier New'
    code_run.font.size = Pt(9.5)
    code_run.font.color.rgb = DARK_GRAY

    # 2. Hardware Wiring and Pin Configuration
    add_heading("2. Hardware Wiring & Pin Configuration", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "To ensure high-performance execution without DMA, SPI, or I2S channel conflicts, the ESP32-S3 uses the following pin layout. "
        "Crucially, the MicroSD Card and ILI9341 TFT display use completely separate SPI buses (SPI2 for SD, SPI3/HSPI for TFT). "
        "Additionally, the MAX98357A speaker operates on I2S Port 0 TX, and the INMP441 microphone is isolated on I2S Port 1 RX."
    )

    # Pin table
    table = doc.add_table(rows=1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr_cells = table.rows[0].cells
    headers = ["Peripheral / Device", "Device Pin Name", "ESP32-S3 GPIO Pin", "Description & Electrical Notes"]
    for i, h_text in enumerate(headers):
        hdr_cells[i].text = h_text
        set_cell_background(hdr_cells[i], "1B365D")
        set_cell_margins(hdr_cells[i], top=120, bottom=120, left=150, right=150)
        hdr_cells[i].paragraphs[0].runs[0].font.bold = True
        hdr_cells[i].paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        hdr_cells[i].paragraphs[0].runs[0].font.size = Pt(10)

    pins_data = [
        ("SSD1306 OLED (I2C)", "SDA", "GPIO 8", "I2C Data line (shared pull-ups)"),
        ("SSD1306 OLED (I2C)", "SCL", "GPIO 9", "I2C Clock line"),
        ("SSD1306 OLED (I2C)", "VCC / GND", "3.3V / GND", "Power lines"),
        
        ("ILI9341 TFT (SPI3 / HSPI)", "CS", "GPIO 10", "Chip Select (TFT Display)"),
        ("ILI9341 TFT (SPI3 / HSPI)", "DC", "GPIO 7", "Data / Command Control Line"),
        ("ILI9341 TFT (SPI3 / HSPI)", "RST", "GPIO 21", "TFT Reset Line"),
        ("ILI9341 TFT (SPI3 / HSPI)", "MOSI", "GPIO 18", "Master Out Slave In (SPI3)"),
        ("ILI9341 TFT (SPI3 / HSPI)", "SCK", "GPIO 19", "Serial Clock (SPI3)"),
        ("ILI9341 TFT (SPI3 / HSPI)", "MISO", "GPIO 20", "Master In Slave Out (SPI3)"),
        ("ILI9341 TFT (SPI3 / HSPI)", "VCC / LED", "5V / 3.3V", "5V power for screen, 3.3V for LED backlight"),
        
        ("MicroSD Card (SPI2 / SPI)", "CS", "GPIO 14", "Dedicated MicroSD Chip Select"),
        ("MicroSD Card (SPI2 / SPI)", "MOSI", "GPIO 11", "Master Out Slave In (SPI2)"),
        ("MicroSD Card (SPI2 / SPI)", "SCK", "GPIO 12", "Serial Clock (SPI2)"),
        ("MicroSD Card (SPI2 / SPI)", "MISO", "GPIO 13", "Master In Slave Out (SPI2)"),
        ("MicroSD Card (SPI2 / SPI)", "VCC / GND", "5V / GND", "Provide stable 5V to SD card module"),
        
        ("INMP441 Microphone (I2S1)", "SD (Data)", "GPIO 6", "I2S Serial Data input"),
        ("INMP441 Microphone (I2S1)", "WS (Clock)", "GPIO 4", "I2S Word Select (Frame Clock)"),
        ("INMP441 Microphone (I2S1)", "SCK (Bit Clock)", "GPIO 5", "I2S Serial Clock (Bit Clock)"),
        ("INMP441 Microphone (I2S1)", "L/R (Channel Select)", "GND", "Hardwired to GND to configure as Left channel"),
        ("INMP441 Microphone (I2S1)", "VDD / GND", "3.3V / GND", "Operating voltage (3.3V max)"),
        
        ("MAX98357A Speaker (I2S0)", "DIN (Data In)", "GPIO 17", "I2S Serial Data output from ESP32"),
        ("MAX98357A Speaker (I2S0)", "LRC (Frame Clock)", "GPIO 16", "I2S Word Select (Frame Clock)"),
        ("MAX98357A Speaker (I2S0)", "BCLK (Bit Clock)", "GPIO 15", "I2S Serial Clock (Bit Clock)"),
        ("MAX98357A Speaker (I2S0)", "VIN / GND", "5V / GND", "Power: MUST be connected to 5V; add a 100uF capacitor"),
        ("MAX98357A Speaker (I2S0)", "GAIN / SD", "Floating", "Unmuted; default +9dB internal gain"),
        
        ("Record Button", "BUTTON_PIN", "GPIO 0", "Internal pull-up. Button presses connect GPIO 0 to GND.")
    ]

    for p_info in pins_data:
        row_cells = table.add_row().cells
        for col_idx, text in enumerate(p_info):
            row_cells[col_idx].text = text
            set_cell_margins(row_cells[col_idx], top=80, bottom=80, left=100, right=100)
            set_cell_borders(row_cells[col_idx])
            row_cells[col_idx].paragraphs[0].runs[0].font.size = Pt(9.5)
            if col_idx == 2:
                row_cells[col_idx].paragraphs[0].runs[0].font.bold = True

    # Page Break
    doc.add_page_break()

    # 3. MicroSD Card Folder Structure & Format Requirements
    add_heading("3. MicroSD Card Folder Structure & Formats", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "To ensure rapid, non-blocking media playback, the MicroSD Card must be formatted as FAT32. "
        "Below is the exact folder hierarchy and the specific file formats expected by the firmware:"
    )

    code_sd = doc.add_paragraph()
    code_sd.paragraph_format.left_indent = Inches(0.2)
    sd_run = code_sd.add_run(
        "SD Card Root (/)\n"
        "├── adventure/             # Folder scanned when voice command contains 'adventure'\n"
        "│   ├── story.mjpeg        # 320x240 video file (Motion JPEG frames)\n"
        "│   └── story.wav          # 16-bit PCM Mono WAV (must share name 'story')\n"
        "├── moral/                 # Folder scanned when voice command contains 'moral' or 'model'\n"
        "│   ├── story.mjpeg        # 320x240 video file\n"
        "│   └── story.wav          # 16-bit PCM Mono WAV\n"
        "├── music.wav              # Triggered by 'play music'\n"
        "├── story.wav              # Triggered by 'play story'\n"
        "├── alarm.wav              # Triggered by 'play alarm' or 'play beep'\n"
        "└── temp_tts.wav           # Generated dynamically to stream and store cloud AI voice\n"
    )
    sd_run.font.name = 'Courier New'
    sd_run.font.size = Pt(10)
    sd_run.font.color.rgb = DARK_GRAY

    doc.add_paragraph().add_run("Crucial Format Specifications:").bold = True
    p_spec1 = doc.add_paragraph(style='List Bullet')
    p_spec1.add_run("WAV Audio Files: ").bold = True
    p_spec1.add_run("Must be uncompressed 16-bit signed PCM WAV format. Resampling to 16000Hz (16kHz) or 22050Hz is required. Streamed TTS files are encoded at 16kHz to prevent static/distortion.")

    p_spec2 = doc.add_paragraph(style='List Bullet')
    p_spec2.add_run("MJPEG Video Files: ").bold = True
    p_spec2.add_run("Must be encoded as JPEG frame streams scaled to fit the 320x240 display. The file must start with a custom 1-byte header representing the target FPS (set to 25 / 0x19), followed by raw JPEG data. No audio is embedded in the MJPEG file; the audio is read from the matching `.wav` file in the same directory.")

    # 4. Libraries & Installation Guide (Arduino & Python)
    add_heading("4. Libraries & System Installation Guide", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph("The complete project utilizes libraries on both the embedded ESP32-S3 client and the Python backend server.")

    add_heading("A. Embedded ESP32-S3 Arduino Libraries", level=2, color=TEAL, size_pt=14)
    doc.add_paragraph("Install these libraries via the Arduino IDE Library Manager (Ctrl+Shift+I):")
    
    lib_table = doc.add_table(rows=1, cols=3)
    lib_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    l_hdr = lib_table.rows[0].cells
    l_hdr[0].text = "Library Name"
    l_hdr[1].text = "Author"
    l_hdr[2].text = "Purpose inside Firmware"
    for cell in l_hdr:
        set_cell_background(cell, "008080")
        set_cell_margins(cell, top=100, bottom=100, left=120, right=120)
        cell.paragraphs[0].runs[0].font.bold = True
        cell.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        cell.paragraphs[0].runs[0].font.size = Pt(10)

    libs = [
        ("Adafruit ILI9341", "Adafruit", "Drives the 2.8\" SPI TFT display using HSPI (SPI3) pins."),
        ("Adafruit GFX Library", "Adafruit", "Provides core graphics operations (rectangles, text, colors)."),
        ("Adafruit SSD1306", "Adafruit", "Drives the I2C OLED display for auxiliary text/state status."),
        ("ArduinoJson", "Benoit Blanchon", "Parses JSON responses containing STT transcriptions and LLM replies."),
        ("JPEGDEC", "Larry Bank", "High-speed, memory-efficient RAM/SD MJPEG video frame decoder."),
        ("ESP32-audioI2S", "Wolle (schreibfaul1)", "Plays local WAVs, streams cloud audio via I2S0, handles SD audio connects.")
    ]
    for name, auth, desc in libs:
        row = lib_table.add_row().cells
        row[0].text = name
        row[1].text = auth
        row[2].text = desc
        for col_idx, cell in enumerate(row):
            set_cell_margins(cell, top=60, bottom=60, left=100, right=100)
            set_cell_borders(cell)
            cell.paragraphs[0].runs[0].font.size = Pt(9.5)
            if col_idx == 0:
                cell.paragraphs[0].runs[0].font.bold = True

    add_heading("B. Python Backend Server Libraries (local/cloud)", level=2, color=TEAL, size_pt=14)
    doc.add_paragraph("Ensure Python 3.11+ is installed. Run the following command inside the backend directories (`voice/` or `server/`) to install dependencies:")
    
    cmd_p = doc.add_paragraph()
    cmd_p.paragraph_format.left_indent = Inches(0.2)
    cmd_run = cmd_p.add_run("pip install flask openai-whisper edge-tts soundfile numpy")
    cmd_run.font.name = "Courier New"
    cmd_run.font.bold = True
    cmd_run.font.size = Pt(10.5)

    doc.add_paragraph().add_run("System-Level Prerequisite: FFmpeg").bold = True
    doc.add_paragraph(
        "The backend server relies on the system-level 'ffmpeg' command to handle audio conversions. "
        "You MUST install FFmpeg on the server host:\n"
        "• Linux: apt-get install -y ffmpeg\n"
        "• Windows: Download from gyan.dev and add the '/bin' folder to the System Environment Path variables."
    )

    # Page Break
    doc.add_page_break()

    # 5. API Keys, Models, and Cloud Configurations
    add_heading("5. API Keys & LLM Cloud Configurations", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "The system delegates heavy computational work (speech recognition, reasoning, and speech generation) to cloud models. "
        "The details are outlined below:"
    )

    doc.add_paragraph().add_run("OpenRouter API Integration:").bold = True
    doc.add_paragraph(
        "The server queries the OpenRouter API for large language model reasoning. The authorization header "
        "expects an API Key. The active API keys in the project codebase are:"
    )
    
    key_p = doc.add_paragraph()
    key_p.paragraph_format.left_indent = Inches(0.2)
    key_run = key_p.add_run(
        "Primary OpenRouter Key: Configure via environment variable 'OPENROUTER_API_KEY'\n\n"
        "NVIDIA NIM API Key: Configure via environment variable 'NVIDIA_API_KEY'"
    )
    key_run.font.name = "Courier New"
    key_run.font.size = Pt(9.5)
    key_run.font.color.rgb = DARK_GRAY

    doc.add_paragraph().add_run("LLM Model Fallback Chain:").bold = True
    doc.add_paragraph(
        "To ensure robust operation, the backend uses a sequential model fallback chain. If a model fails or encounters rate limits, "
        "the server loops through the list until a successful completion is achieved:"
    )
    
    models = [
        "1. google/gemini-2.0-flash:free (Primary)",
        "2. meta-llama/llama-3.3-70b-instruct:free",
        "3. deepseek/deepseek-r1:free",
        "4. google/gemma-4-31b-it:free",
        "5. qwen/qwen3-next-80b-a3b-instruct:free",
        "6. meta-llama/llama-3.2-3b-instruct:free",
        "7. liquid/lfm-2.5-1.2b-instruct:free"
    ]
    for m in models:
        doc.add_paragraph(m, style='List Bullet')

    # 6. Backend Server Architecture & Endpoints
    add_heading("6. Backend Server Architecture & Endpoints", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "The Python backend server handles client connections via HTTP POST requests. It performs Speech-To-Text (STT) "
        "using Whisper, reasons using OpenRouter, and generates Text-To-Speech (TTS) voice streams using Edge TTS."
    )

    add_heading("A. Endpoints Specification", level=2, color=TEAL, size_pt=14)
    
    doc.add_paragraph().add_run("1. POST /ask (Speech-to-Text, Reasoning & Media Routing)").bold = True
    doc.add_paragraph(
        "• Request Body: Raw WAV binary payload (16kHz, mono, 16-bit PCM).\n"
        "• Process:\n"
        "  a) Reads WAV data and parses it as a numpy array using soundfile.\n"
        "  b) Transcribes text using Whisper (whisper_model.transcribe).\n"
        "  c) Detects if it's a song request or video request. For video requests (containing 'video'/'movie'), it downloads and converts the first 30 seconds of the YouTube video to MJPEG + WAV on-the-fly.\n"
        "  d) Otherwise, reasons using NVIDIA NIM / OpenRouter / Hugging Face.\n"
        "• Response Body: JSON object:\n"
        "  { \"user_text\": \"[Question]\", \"ai_reply\": \"[LLM Answer]\", \"audio_url\": \"[Audio Stream/Download Link]\", \"video_url\": \"[Video Download Link]\" }"
    )

    doc.add_paragraph().add_run("2. POST /speak (Text-to-Speech Generation)").bold = True
    doc.add_paragraph(
        "• Request Body: Plain text (string).\n"
        "• Process:\n"
        "  a) Edge-TTS synthesizes text to MP3 using voice 'en-US-GuyNeural' at rate '+40%'.\n"
        "  b) FFmpeg converts MP3 to WAV using specific parameters:\n"
        "     -ar 16000 (16kHz sampling rate)\n"
        "     -ac 1 (Mono channel)\n"
        "     -filter:a \"volume=3.0\" (3x Digital Volume Gain Boost)\n"
        "  c) WAV file is streamed back to the client as raw binary.\n"
        "• Response Body: Raw WAV audio stream."
    )

    doc.add_paragraph().add_run("3. GET /download_video (On-the-Fly MJPEG Serving)").bold = True
    doc.add_paragraph(
        "• Request Query: ?q=<hash> (Unique query hash)\n"
        "• Response Body: Custom MJPEG video file stream (320x240, 25 FPS, max 30 seconds) prepended with 1-byte FPS header."
    )

    doc.add_paragraph().add_run("4. GET /download_audio (On-the-Fly Audio Serving)").bold = True
    doc.add_paragraph(
        "• Request Query: ?q=<hash> (Unique query hash)\n"
        "• Response Body: WAV audio file stream (22050Hz, mono, 16-bit PCM, max 30 seconds)."
    )

    add_heading("B. Running & Deploying the Server", level=2, color=TEAL, size_pt=14)
    
    doc.add_paragraph().add_run("Option 1: Deploy on Hugging Face Spaces (Docker)").bold = True
    doc.add_paragraph(
        "Hugging Face Spaces runs the Dockerfile directly. To update or redeploy, commit and push changes in the 'voice/' folder:\n"
        "  git push origin main\n"
        "Whisper weights are pre-downloaded to '/cache' during Docker build to ensure immediate readiness and prevent request timeouts."
    )

    doc.add_paragraph().add_run("Option 2: Deploy on Firebase Cloud Functions").bold = True
    doc.add_paragraph(
        "The project is mapped to the Firebase project 'pills-dispenser-72e4e'. The Flask app is wrapped using "
        "firebase_functions.https_fn.on_request with 2GB memory allocated to support Whisper inference. "
        "To deploy, run the following command from the root directory:\n"
        "  firebase deploy --only functions"
    )

    # Page Break
    doc.add_page_break()

    # 7. Video Converter Pipeline (FFmpeg Details)
    add_heading("7. Video Converter Pipeline (How Media is Prepared)", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph(
        "Because the ESP32-S3 lacks the processing power to decode standard MP4 or H.264 streams, video files must be converted "
        "into a raw Motion JPEG (.mjpeg) format. The desktop script 'videoConverter/videoConvert.py' automates this conversion "
        "using FFmpeg with customized encoding parameters."
    )

    add_heading("A. Conversion Process & Python Logic", level=2, color=TEAL, size_pt=14)
    doc.add_paragraph(
        "The script scans the 'input_videos/' folder for video files (.mp4, .mkv, .avi, etc.). For each video, it runs two FFmpeg commands "
        "to extract audio and encode video separately:"
    )

    doc.add_paragraph().add_run("1. Audio Extraction command:").bold = True
    cmd1_p = doc.add_paragraph()
    cmd1_p.paragraph_format.left_indent = Inches(0.2)
    cmd1_run = cmd1_p.add_run("ffmpeg -y -i <input_file> -vn -ac 1 -ar 22050 -acodec pcm_s16le <output>.wav")
    cmd1_run.font.name = "Courier New"
    cmd1_run.font.size = Pt(10)
    cmd1_run.font.color.rgb = DARK_GRAY

    doc.add_paragraph().add_run("2. Video Encoding command:").bold = True
    cmd2_p = doc.add_paragraph()
    cmd2_p.paragraph_format.left_indent = Inches(0.2)
    cmd2_run = cmd2_p.add_run("ffmpeg -y -i <input_file> -vf scale=320:-2 -c:v mjpeg -q:v 7 -r 25 -an <temp_file>.mjpeg")
    cmd2_run.font.name = "Courier New"
    cmd2_run.font.size = Pt(10)
    cmd2_run.font.color.rgb = DARK_GRAY

    doc.add_paragraph().add_run("B. Custom Single-Byte FPS Header Injection").bold = True
    doc.add_paragraph(
        "Once FFmpeg outputs the temporary raw MJPEG file, the Python script reads the entire binary into memory. "
        "Before saving, it prepends a single byte representing the target frame rate (25 FPS, represented as byte 0x19 / decimal 25). "
        "The final .mjpeg file layout on disk is:"
    )
    
    layout_p = doc.add_paragraph()
    layout_p.paragraph_format.left_indent = Inches(0.2)
    layout_run = layout_p.add_run(
        "===================================================================\n"
        "Byte 0 (1-byte)         : Target FPS (0x19 = 25 FPS)\n"
        "Byte 1 to End (N-bytes) : Raw MJPEG stream (SOI 0xFFD8 to EOI 0xFFD9)\n"
        "==================================================================="
    )
    layout_run.font.name = "Courier New"
    layout_run.font.size = Pt(9.5)
    layout_run.font.color.rgb = DARK_GRAY

    doc.add_paragraph(
        "The ESP32 firmware reads this first byte at start of playback, uses it to calculate the delay interval "
        "(1000 / FPS = 40ms per frame), and skips to byte 1 to begin JPEGDEC decoding."
    )

    # 8. End-to-End Execution Processes
    add_heading("8. Setup & Execution Guide (Process Sequence)", level=1, color=NAVY, size_pt=18)
    doc.add_paragraph("Follow these exact steps to run and test the complete system:")

    doc.add_paragraph().add_run("Step 1: MicroSD Card Preparation").bold = True
    doc.add_paragraph(
        "1. Format your MicroSD card (16GB/32GB) to FAT32.\n"
        "2. Create two directories: '/adventure' and '/moral'.\n"
        "3. Convert your videos using 'videoConvert.py' and place the resulting files in the directories:\n"
        "   - '/adventure/story.mjpeg' & '/adventure/story.wav'\n"
        "   - '/moral/story.mjpeg' & '/moral/story.wav'\n"
        "4. Place any root files (e.g. 'music.wav', 'alarm.wav', 'story.wav') in the root directory.\n"
        "5. Insert the card into the ESP32-S3 MicroSD card slot."
    )

    doc.add_paragraph().add_run("Step 2: Flash ESP32-S3 Client Firmware").bold = True
    doc.add_paragraph(
        "1. Open 'voice_ai/voice_ai.ino' in the Arduino IDE.\n"
        "2. Configure your WiFi credentials (ssid and password variables).\n"
        "3. Configure your server endpoints (askURL and speakURL variables).\n"
        "4. In the Board Manager, select 'ESP32S3 Dev Module'. Ensure PSRAM is set to 'OPI PSRAM' or 'Enabled'.\n"
        "5. Compile and upload the sketch to your board over USB."
    )

    doc.add_paragraph().add_run("Step 3: Test Interaction Flow").bold = True
    doc.add_paragraph(
        "1. Power on the ESP32-S3. The OLED and TFT screens will show the WiFi connection progress.\n"
        "2. Once connected, screens will display 'READY' and Serial Monitor will output 'Press button to record'.\n"
        "3. Press and release the button (GPIO 0). Recording starts; screen shows 'REC Xs'. Speak your question.\n"
        "4. Press the button again to stop. Client sends WAV to server and displays 'THINKING...'.\n"
        "5. If you ask for a regular query (e.g. 'what is the date?'):\n"
        "   - Server returns response text. Client streams TTS audio, writes it to SD card (/temp_tts.wav), and plays it.\n"
        "6. If you speak a media command (contains 'adventure' or 'moral'/'model'):\n"
        "   - Firmware opens SD card folder, loads the video and matching audio file, and plays them in sync."
    )

    # Footer/End Notes
    p_end = doc.add_paragraph()
    p_end.paragraph_format.space_before = Pt(24)
    run_end = p_end.add_run("--- End of Technical Report ---")
    run_end.font.italic = True
    run_end.font.color.rgb = DARK_GRAY

    # Save Word Document
    saved_successfully = False
    for i in range(1, 50):
        out_path = "ESP32_Voice_AI_System_Manual.docx" if i == 1 else f"ESP32_Voice_AI_System_Manual_v{i}.docx"
        try:
            doc.save(out_path)
            print(f"[OK] Word Document saved at {os.path.abspath(out_path)}")
            saved_successfully = True
            break
        except PermissionError:
            print(f"[WARN] File is locked: {out_path}")
            continue
    if not saved_successfully:
        print("[ERROR] Could not save word document to any version.")
    write_markdown_fallback()

def write_markdown_fallback():
    md_content = """# ESP32-S3 Voice AI & Media Player System Manual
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
"""
    with open("SYSTEM_REPORT.md", "w", encoding="utf-8") as f:
        f.write(md_content)
    print("[OK] Markdown fallback written to SYSTEM_REPORT.md")

if __name__ == "__main__":
    install_and_generate()
