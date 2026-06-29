import os
import sys
import io
import time
import json
import urllib.request
import urllib.error
import subprocess
import tempfile
import asyncio
import traceback
import numpy as np
import soundfile as sf
import whisper
from flask import Flask, request, jsonify, Response, send_file
import edge_tts
import re
import hashlib
import struct

# Fix console encoding
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ─── Configuration ────────────────────────────────────────────────────
DEFAULT_API_KEY = "YOUR_OPENROUTER_API_KEY_HERE"
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", DEFAULT_API_KEY)

DEFAULT_NVIDIA_KEY = "YOUR_NVIDIA_API_KEY_HERE"
NVIDIA_API_KEY = os.environ.get("NVIDIA_API_KEY", DEFAULT_NVIDIA_KEY)
WHISPER_MODEL = "base.en"
PORT = int(os.environ.get("PORT", 7860))
HOST = "0.0.0.0"

# Init Whisper
print(f"[INIT] Loading Whisper '{WHISPER_MODEL}' from cache...")
whisper_model = whisper.load_model(WHISPER_MODEL, download_root="/cache")
print("[INIT] Whisper ready.")

app = Flask(__name__)

# Track session languages per client IP
user_sessions = {}

# Language name mapping for LLM prompts
LANG_NAMES = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "gu": "Gujarati",
    "bn": "Bengali",
    "mr": "Marathi"
}

# Voice select logic based on unicode character detection & fallback
def get_voice_for_text(text, session_lang="en"):
    # Detect language by character ranges
    has_tamil = any('\u0b80' <= c <= '\u0bff' for c in text)
    has_hindi_marathi = any('\u0900' <= c <= '\u097f' for c in text)
    has_telugu = any('\u0c00' <= c <= '\u0c7f' for c in text)
    has_kannada = any('\u0c80' <= c <= '\u0cff' for c in text)
    has_malayalam = any('\u0d00' <= c <= '\u0d7f' for c in text)
    has_bengali = any('\u0980' <= c <= '\u09ff' for c in text)
    has_gujarati = any('\u0a80' <= c <= '\u0aff' for c in text)

    if has_tamil:
        return "ta-IN-ValluvarNeural", "ta"
    elif has_telugu:
        return "te-IN-MohanNeural", "te"
    elif has_kannada:
        return "kn-IN-GaganNeural", "kn"
    elif has_malayalam:
        return "ml-IN-MidhunNeural", "ml"
    elif has_gujarati:
        return "gu-IN-NiranjanNeural", "gu"
    elif has_bengali:
        return "bn-IN-BashkarNeural", "bn"
    elif has_hindi_marathi:
        # Default to Swara/Madhur for Hindi
        return "hi-IN-MadhurNeural", "hi"
    
    # Fallback to session language if it's set
    if session_lang == "ta":
        return "ta-IN-ValluvarNeural", "ta"
    elif session_lang == "hi":
        return "hi-IN-MadhurNeural", "hi"
    elif session_lang == "te":
        return "te-IN-MohanNeural", "te"
    elif session_lang == "kn":
        return "kn-IN-GaganNeural", "kn"
    elif session_lang == "ml":
        return "ml-IN-MidhunNeural", "ml"
    elif session_lang == "gu":
        return "gu-IN-NiranjanNeural", "gu"
    elif session_lang == "bn":
        return "bn-IN-BashkarNeural", "bn"
    elif session_lang == "mr":
        return "mr-IN-ManoharNeural", "mr"
    
    return "en-IN-PrabhatNeural", "en"  # Natural Indian English male voice

async def generate_edge_tts_async(text, output_mp3, voice="en-IN-PrabhatNeural"):
    # Normalize curly single quotes
    safe_text = text.replace("’", "'").replace("‘", "'")
    if len(safe_text) > 10000:
        safe_text = safe_text[:9997] + "..."
    
    communicate = edge_tts.Communicate(safe_text, voice, rate="+30%")
    await communicate.save(output_mp3)

def generate_tts(text, output_file, voice="en-IN-PrabhatNeural", out_format="mp3"):
    try:
        # Create a temporary MP3 file path
        fd, tmp_mp3 = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        
        # Run the async edge-tts generator
        asyncio.run(generate_edge_tts_async(text, tmp_mp3, voice))
        
        if out_format == "mp3":
            # Boost volume of MP3 by 3.0x using FFmpeg and output as MP3
            subprocess.run([
                "ffmpeg", "-y",
                "-i", tmp_mp3,
                "-filter:a", "volume=3.0",
                "-codec:a", "libmp3lame",
                "-b:a", "48k",
                output_file
            ], check=True, capture_output=True)
        else:
            # Convert MP3 to 16kHz, mono, 16-bit PCM WAV with 3.0x volume boost
            subprocess.run([
                "ffmpeg", "-y",
                "-i", tmp_mp3,
                "-ar", "16000",
                "-ac", "1",
                "-filter:a", "volume=3.0",
                "-f", "wav",
                output_file
            ], check=True, capture_output=True)
        
        # Clean up temp MP3
        if os.path.exists(tmp_mp3):
            os.unlink(tmp_mp3)
            
        return os.path.exists(output_file) and os.path.getsize(output_file) > 44
    except Exception as e:
        print(f"[TTS] Error: {e}")
        return False

def search_archive_org_audio(query):
    try:
        # Search for audio items matching the query on Archive.org
        search_url = f"https://archive.org/advancedsearch.php?q=title:({urllib.parse.quote(query)})+AND+mediatype:(audio)&fl[]=identifier,title&sort[]=downloads+desc&output=json&rows=5"
        req = urllib.request.Request(
            search_url,
            headers={'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            res_json = json.loads(response.read().decode('utf-8'))
            docs = res_json.get('response', {}).get('docs', [])
            for doc in docs:
                identifier = doc.get('identifier')
                title = doc.get('title')
                if identifier:
                    # Get metadata for this item to find MP3 files
                    meta_url = f"https://archive.org/metadata/{identifier}"
                    req_meta = urllib.request.Request(meta_url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req_meta, timeout=5) as res_meta:
                        meta_json = json.loads(res_meta.read().decode('utf-8'))
                        files = meta_json.get('files', [])
                        # Find the first MP3 file
                        for file in files:
                            name = file.get('name', '')
                            if name.endswith('.mp3'):
                                file_url = f"https://archive.org/download/{identifier}/{name}"
                                return file_url, title
    except Exception as e:
        print(f"[Archive.org] Error searching audio: {e}")
    return None, None

def search_ddg_archive_org_mp3(query):
    try:
        search_query = f"{query} site:archive.org/download"
        url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(search_query)}"
        req = urllib.request.Request(
            url,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            html = response.read().decode('utf-8', errors='ignore')
            # Extract download page links
            links = re.findall(r'href="https?://(?:www\.)?archive\.org/download/([a-zA-Z0-9_-]+)"', html)
            if links:
                identifier = links[0]
                # Fetch metadata
                meta_url = f"https://archive.org/metadata/{identifier}"
                req_meta = urllib.request.Request(meta_url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req_meta, timeout=5) as res_meta:
                    meta_json = json.loads(res_meta.read().decode('utf-8'))
                    files = meta_json.get('files', [])
                    for file in files:
                        name = file.get('name', '')
                        if name.endswith('.mp3'):
                            file_url = f"https://archive.org/download/{identifier}/{name}"
                            return file_url, meta_json.get('metadata', {}).get('title', query)
    except Exception as e:
        print(f"[DDG-Archive] Error: {e}")
    return None, None

def get_youtube_audio_url(query, force_youtube=False):
    # Strategy 1: YouTube direct search (if forced)
    if force_youtube:
        try:
            import yt_dlp
            ydl_opts = {
                'format': 'bestaudio[protocol^=http]/best[protocol^=http]/bestaudio',
                'noplaylist': True,
                'quiet': True,
                'default_search': 'ytsearch',
                'extract_flat': False,
                'nocheckcertificate': True,
                'source_address': '0.0.0.0',
                'http_headers': {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.5',
                }
            }
            print(f"[YT-DL] YouTube keyword detected. Searching YouTube directly for: '{query}'")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(query, download=False)
                if 'entries' in info:
                    entry = info['entries'][0]
                else:
                    entry = info
                
                best_url = None
                formats = entry.get('formats', [])
                for f in formats:
                    url = f.get('url', '')
                    protocol = f.get('protocol', '')
                    ext = f.get('ext', '')
                    if '.m3u8' in url or 'm3u8' in protocol or 'm3u8' in ext:
                        continue
                    if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                        best_url = url
                        if ext in ['m4a', 'mp3', 'aac']:
                            break
                
                if not best_url and 'url' in entry:
                    url = entry['url']
                    if '.m3u8' not in url:
                        best_url = url
                        
                if best_url:
                    return best_url, entry.get('title', 'Song')
        except Exception as e:
            print(f"[YT-DL] YouTube direct search failed: {e}. Falling back to SoundCloud/Archive...")

    # Normal selective chain: SoundCloud -> Archive.org -> DuckDuckGo (skipping YouTube to avoid timeouts)
    try:
        import yt_dlp
        ydl_opts = {
            'format': 'bestaudio[protocol^=http]/best[protocol^=http]/bestaudio',
            'noplaylist': True,
            'quiet': True,
            'default_search': 'scsearch',
            'extract_flat': False,
            'nocheckcertificate': True,
        }
        print(f"[YT-DL] Strategy 1: Trying SoundCloud search for: '{query}'")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query, download=False)
            if 'entries' in info:
                entry = info['entries'][0]
            else:
                entry = info
            
            best_url = None
            formats = entry.get('formats', [])
            for f in formats:
                url = f.get('url', '')
                protocol = f.get('protocol', '')
                ext = f.get('ext', '')
                if '.m3u8' in url or 'm3u8' in protocol or 'm3u8' in ext:
                    continue
                if f.get('acodec') != 'none':
                    best_url = url
                    if ext in ['mp3', 'm4a', 'aac']:
                        break
            
            if not best_url and 'url' in entry:
                url = entry['url']
                if '.m3u8' not in url:
                    best_url = url
                    
            if best_url:
                return best_url, entry.get('title', 'Song')
    except Exception as e:
        print(f"[YT-DL] SoundCloud search failed: {e}")

    # Strategy 2: Archive.org API search (Super fast, open API, never blocked)
    print(f"[YT-DL] Strategy 2: Trying Archive.org search for: '{query}'")
    url, title = search_archive_org_audio(query)
    if url:
        return url, title

    # Strategy 3: DuckDuckGo + Archive.org Search (DuckDuckGo is fast, never blocks)
    print(f"[YT-DL] Strategy 3: Trying DDG + Archive.org search for: '{query}'")
    url, title = search_ddg_archive_org_mp3(query)
    if url:
        return url, title

    return None, None

def convert_youtube_video_on_the_fly(query):
    query_hash = hashlib.md5(query.encode('utf-8')).hexdigest()
    tmp_dir = tempfile.gettempdir()
    out_mjpeg = os.path.join(tmp_dir, f"video_{query_hash}.mjpeg")
    out_wav = os.path.join(tmp_dir, f"audio_{query_hash}.wav")
    
    # Check if cached
    if os.path.exists(out_mjpeg) and os.path.exists(out_wav):
        print(f"[VIDEO-CONV] Using cached video/audio for: '{query}'")
        return query_hash, out_mjpeg, out_wav
        
    print(f"[VIDEO-CONV] Starting conversion for: '{query}'")
    import yt_dlp
    ydl_opts = {
        'format': 'best[ext=mp4]/best',
        'noplaylist': True,
        'quiet': True,
        'default_search': 'ytsearch',
        'extract_flat': False,
        'nocheckcertificate': True,
        'source_address': '0.0.0.0',
    }
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(query, download=False)
        if 'entries' in info:
            entry = info['entries'][0]
        else:
            entry = info
        
        video_url = entry.get('url')
        if not video_url:
            raise Exception("No video stream URL found")
        
        temp_mjpeg = os.path.join(tmp_dir, f"temp_{query_hash}.mjpeg")
        
        # Audio: Convert first 30 seconds to 22050Hz Mono 16-bit WAV
        cmd_audio = [
            "ffmpeg", "-y", "-i", video_url,
            "-ss", "00:00:00", "-t", "30",
            "-vn", "-ac", "1", "-ar", "22050",
            "-acodec", "pcm_s16le", out_wav
        ]
        
        # Video: Convert first 30 seconds to 320x240 MJPEG at 25 FPS
        cmd_video = [
            "ffmpeg", "-y", "-i", video_url,
            "-ss", "00:00:00", "-t", "30",
            "-vf", "scale=320:240",
            "-c:v", "mjpeg", "-q:v", "9",
            "-r", "25", "-an", temp_mjpeg
        ]
        
        print("[VIDEO-CONV] Running FFmpeg audio extraction...")
        subprocess.run(cmd_audio, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        print("[VIDEO-CONV] Running FFmpeg video scaling/conversion...")
        subprocess.run(cmd_video, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        # Prepend FPS header (0x19 = 25 FPS)
        with open(temp_mjpeg, 'rb') as f_in:
            video_data = f_in.read()
        
        with open(out_mjpeg, 'wb') as f_out:
            f_out.write(struct.pack('B', 25))
            f_out.write(video_data)
        
        if os.path.exists(temp_mjpeg):
            os.remove(temp_mjpeg)
            
        print(f"[VIDEO-CONV] Conversion complete for: '{query}'")
        return query_hash, out_mjpeg, out_wav

def ask_nvidia(user_text, lang="en"):
    if not NVIDIA_API_KEY:
        print("[AI-NVIDIA] No NVIDIA API key configured.")
        return None
        
    API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
    current_time_str = time.strftime('%A, %B %d, %Y %I:%M %p')
    lang_name = LANG_NAMES.get(lang, "English")
    
    system_prompt = (
        f"You are a warm, highly expressive, and emotional voice assistant named Alexa. Current time is {current_time_str}. "
        f"The current conversation language is {lang_name}. You MUST reply in {lang_name} using its native script (for example, use Tamil letters for Tamil, Hindi letters for Hindi). "
        "Reply in one or two short, warm, and natural sentences only. However, if the user explicitly asks for "
        "a story, joke, or long explanation, you may reply with a longer response matching their request. "
        "Keep your replies empathetic and connect with human emotions. Do not use markdown. If asked about real-time information "
        "that you do not know, briefly state that you do not have live search capability."
    )

    models_to_try = [
        "meta/llama-3.3-70b-instruct",
        "nvidia/llama-3.1-nemotron-70b-instruct",
        "meta/llama-3.1-8b-instruct",
        "nvidia/nemotron-mini-4b-instruct"
    ]

    last_error = None
    for model in models_to_try:
        print(f"[AI-NVIDIA] Trying model: {model}...")
        data = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ],
            "max_tokens": 1024,
            "temperature": 0.7
        }

        req = urllib.request.Request(
            API_URL,
            data=json.dumps(data).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {NVIDIA_API_KEY}"
            },
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                res_body = response.read().decode("utf-8")
                res_json = json.loads(res_body)
                choices = res_json.get("choices", [])
                if not choices:
                    continue

                msg = choices[0].get("message", {})
                reply = msg.get("content")
                if not reply:
                    continue

                reply = reply.strip()
                if not reply:
                    continue

                if "<think>" in reply:
                    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()

                print(f"[AI-NVIDIA] Successfully got response from model: {model}")
                return reply

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            print(f"[NVIDIA API ERROR] Model {model} HTTP {e.code}: {e.reason}\nBody: {err_body}")
            last_error = e
        except Exception as e:
            print(f"[NVIDIA API ERROR] Model {model} error: {e}")
            last_error = e

    if last_error:
        print(f"[AI-NVIDIA] All NVIDIA models failed: {last_error}")
    return None

def ask_openrouter(user_text, lang="en"):
    API_URL = "https://openrouter.ai/api/v1/chat/completions"

    # Inject live date/time and active language instructions
    current_time_str = time.strftime('%A, %B %d, %Y %I:%M %p')
    lang_name = LANG_NAMES.get(lang, "English")
    
    system_prompt = (
        f"You are a warm, highly expressive, and emotional voice assistant named Alexa. Current time is {current_time_str}. "
        f"The current conversation language is {lang_name}. You MUST reply in {lang_name} using its native script (for example, use Tamil letters for Tamil, Hindi letters for Hindi). "
        "Reply in one or two short, warm, and natural sentences only. However, if the user explicitly asks for "
        "a story, joke, or long explanation, you may reply with a longer response matching their request. "
        "Keep your replies empathetic and connect with human emotions. Do not use markdown. If asked about real-time information "
        "that you do not know, briefly state that you do not have live search capability."
    )

    models_to_try = [
        "google/gemma-4-31b-it:free",
        "meta-llama/llama-3.3-70b-instruct:free",
        "qwen/qwen3-next-80b-a3b-instruct:free",
        "meta-llama/llama-3.2-3b-instruct:free",
        "liquid/lfm-2.5-1.2b-instruct:free",
        "openrouter/free"
    ]

    last_error = None
    for model in models_to_try:
        print(f"[AI] Trying model: {model}...")
        data = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ],
            "max_tokens": 2000,
            "temperature": 0.7
        }

        req = urllib.request.Request(
            API_URL,
            data=json.dumps(data).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://github.com/google/antigravity-ide",
                "X-Title": "ESP32 Voice AI Assistant"
            },
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                res_body = response.read().decode("utf-8")
                res_json = json.loads(res_body)
                choices = res_json.get("choices", [])
                if not choices:
                    continue

                msg = choices[0].get("message", {})
                if msg.get("refusal"):
                    continue

                reply = msg.get("content")
                if not reply:
                    continue

                reply = reply.strip()
                if not reply:
                    continue

                if "<think>" in reply:
                    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip()

                print(f"[AI] Successfully got response from model: {model}")
                return reply

        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            print(f"[API ERROR] Model {model} HTTP {e.code}: {e.reason}\nBody: {err_body}")
            last_error = e
        except Exception as e:
            print(f"[API ERROR] Model {model} error: {e}")
            last_error = e

    if last_error:
        raise last_error
    raise Exception("All models failed to generate response.")

def ask_huggingface(user_text, lang="en"):
    print("[AI] Trying Hugging Face Serverless Inference fallback...")
    HF_TOKEN = os.environ.get("HF_TOKEN")
    
    current_time_str = time.strftime('%A, %B %d, %Y %I:%M %p')
    lang_name = LANG_NAMES.get(lang, "English")
    
    system_prompt = (
        f"You are a warm, highly expressive, and emotional voice assistant named Alexa. Current time is {current_time_str}. "
        f"The current conversation language is {lang_name}. You MUST reply in {lang_name} using its native script (for example, use Tamil letters for Tamil, Hindi letters for Hindi). "
        "Reply in one or two short, warm, and natural sentences only. Empathize and connect with human emotions. Do not use markdown."
    )
    
    models = [
        "Qwen/Qwen2.5-7B-Instruct",
        "meta-llama/Llama-3.2-3B-Instruct"
    ]
    
    for model_id in models:
        url = f"https://api-inference.huggingface.co/models/{model_id}/v1/chat/completions"
        data = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text}
            ],
            "max_tokens": 150,
            "temperature": 0.7
        }
        
        headers = {
            "Content-Type": "application/json"
        }
        if HF_TOKEN:
            headers["Authorization"] = f"Bearer {HF_TOKEN}"
            
        req = urllib.request.Request(
            url,
            data=json.dumps(data).encode("utf-8"),
            headers=headers,
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as response:
                res_body = response.read().decode("utf-8")
                res_json = json.loads(res_body)
                choices = res_json.get("choices", [])
                if choices:
                    reply = choices[0].get("message", {}).get("content", "").strip()
                    if reply:
                        print(f"[AI] Successfully got response from Hugging Face model: {model_id}")
                        return reply
        except Exception as e:
            print(f"[HF API ERROR] Model {model_id} failed: {e}")
            
    return None

@app.route("/")
def home():
    return "ESP32 Voice AI (Cloud) — POST /ask, GET/POST /speak", 200

@app.route("/download_video")
def download_video():
    q_hash = request.args.get("q", "").strip()
    if not q_hash:
        return "Missing q parameter", 400
    tmp_dir = tempfile.gettempdir()
    file_path = os.path.join(tmp_dir, f"video_{q_hash}.mjpeg")
    if os.path.exists(file_path):
        return send_file(file_path, mimetype="video/x-motion-jpeg")
    return "File not found", 404

@app.route("/download_audio")
def download_audio():
    q_hash = request.args.get("q", "").strip()
    if not q_hash:
        return "Missing q parameter", 400
    tmp_dir = tempfile.gettempdir()
    file_path = os.path.join(tmp_dir, f"audio_{q_hash}.wav")
    if os.path.exists(file_path):
        return send_file(file_path, mimetype="audio/wav")
    return "File not found", 404

@app.route("/ask", methods=["POST"])
def ask():
    try:
        t_start = time.time()
        audio_data = request.data
        if not audio_data:
            return jsonify({"user_text": "", "ai_reply": "No audio received."}), 200

        print(f"[STT] Received {len(audio_data)} bytes")
        
        # Load audio into numpy using soundfile
        audio_np, sample_rate = sf.read(io.BytesIO(audio_data), dtype="float32")

        if audio_np.ndim > 1:
            audio_np = audio_np.mean(axis=1)
        if sample_rate != 16000:
            tgt = int(len(audio_np) * 16000 / sample_rate)
            audio_np = np.interp(
                np.linspace(0, len(audio_np), tgt),
                np.arange(len(audio_np)), audio_np
            ).astype(np.float32)

        # Remove DC offset and normalize
        audio_np = audio_np - np.mean(audio_np)
        peak = np.max(np.abs(audio_np))
        mean = np.mean(np.abs(audio_np))
        print(f"[STT] Audio amplitude: max={peak:.4f}, mean={mean:.4f}")
        if peak > 0.001:
            audio_np = audio_np / peak * 0.95

        # Transcribe using Whisper
        t1 = time.time()
        result = whisper_model.transcribe(audio_np, language="en", fp16=False)
        user_text = result["text"].strip()
        t_stt = time.time() - t1
        print(f"[STT] '{user_text}' ({t_stt:.1f}s)")

        if not user_text:
            return jsonify({"user_text": "", "ai_reply": "I did not hear you."}), 200

        # Retrieve or initialize session language
        client_ip = request.remote_addr or "default"
        session = user_sessions.setdefault(client_ip, {"lang": "en"})

        # Check if user explicitly switches language
        user_lower = user_text.lower()
        if "switch to tamil" in user_lower or "speak in tamil" in user_lower or "tamil la pesu" in user_lower:
            session["lang"] = "ta"
        elif "switch to hindi" in user_lower or "speak in hindi" in user_lower or "hindi me baat karo" in user_lower:
            session["lang"] = "hi"
        elif "switch to telugu" in user_lower or "speak in telugu" in user_lower or "telugu lo matladu" in user_lower:
            session["lang"] = "te"
        elif "switch to kannada" in user_lower or "speak in kannada" in user_lower or "kannada dalli matadu" in user_lower:
            session["lang"] = "kn"
        elif "switch to malayalam" in user_lower or "speak in malayalam" in user_lower or "malayalathil samsarikku" in user_lower:
            session["lang"] = "ml"
        elif "switch to english" in user_lower or "speak in english" in user_lower:
            session["lang"] = "en"

        # Check if user wants to play a song or video from the internet
        audio_url = ""
        video_url = ""
        local_keywords = ["adventure", "moral", "model", "story", "alarm", "beep"]
        is_play_request = "play" in user_lower and not any(kw in user_lower for kw in local_keywords)
        
        if is_play_request:
            is_video_request = "video" in user_lower or "movie" in user_lower
            force_youtube = "youtube" in user_lower
            
            # Clean search query (remove play, video, movie, youtube, prepositions, and trailing punctuation)
            search_query = user_text
            search_query = re.sub(r'(?i)\b(?:from\s+youtube|on\s+youtube|youtube|video|movie)\b', '', search_query)
            search_query = re.sub(r'(?i).*?\bplay\s+(?:me\s+)?(?:a\s+)?', '', search_query).strip()
            search_query = re.sub(r'[?.!,\s]+$', '', search_query).strip()
            search_query = re.sub(r'(?i)\b(?:on|from|to|for|at|with|in)\b\s*$', '', search_query).strip()
            search_query = re.sub(r'[?.!,\s]+$', '', search_query).strip()
            
            # If active language is e.g. Tamil, append it to search to find the correct version
            if session["lang"] != "en":
                search_query += " " + LANG_NAMES.get(session["lang"], "")
            
            if is_video_request:
                print(f"[VIDEO] Request for YouTube video: '{search_query}'")
                try:
                    # Run on-the-fly video conversion
                    q_hash, _, _ = convert_youtube_video_on_the_fly(search_query)
                    
                    # Construct download endpoints (relative to request host/scheme)
                    base_host = request.host_url.rstrip('/')
                    video_url = f"{base_host}/download_video?q={q_hash}"
                    audio_url = f"{base_host}/download_audio?q={q_hash}"
                    
                    ai_reply = f"Downloading video for {search_query}."
                    t_total = time.time() - t_start
                    print(f"[TOTAL-VIDEO] Converted and resolved video download URLs in {t_total:.1f}s")
                    return jsonify({
                        "user_text": user_text,
                        "ai_reply":  ai_reply,
                        "audio_url": audio_url,
                        "video_url": video_url
                    }), 200
                except Exception as e:
                    print(f"[VIDEO ERROR] On-the-fly conversion failed: {e}")
                    ai_reply = f"Failed to download video: {e}"
                    return jsonify({
                        "user_text": user_text,
                        "ai_reply":  ai_reply,
                        "audio_url": "",
                        "video_url": ""
                    }), 200
            else:
                print(f"[SONG] Searching YouTube fallback: '{search_query}' (Force: {force_youtube})")
                stream_url, song_title = get_youtube_audio_url(search_query, force_youtube=force_youtube)
                if stream_url:
                    audio_url = stream_url
                    ai_reply = f"Playing {song_title} from the internet."
                    t_total = time.time() - t_start
                    print(f"[TOTAL-SONG] Resolved song stream in {t_total:.1f}s")
                    return jsonify({
                        "user_text": user_text,
                        "ai_reply":  ai_reply,
                        "audio_url": audio_url,
                        "video_url": ""
                    }), 200

        # Ask NVIDIA API, then OpenRouter, then Hugging Face Serverless
        t2 = time.time()
        ai_reply = None
        try:
            ai_reply = ask_nvidia(user_text, session["lang"])
            if ai_reply:
                t_ai = time.time() - t2
                print(f"[AI] NVIDIA API: '{ai_reply}' ({t_ai:.1f}s)")
        except Exception as nve:
            print(f"[AI] NVIDIA API error: {nve}. Trying OpenRouter...")

        if not ai_reply:
            try:
                ai_reply = ask_openrouter(user_text, session["lang"])
                t_ai = time.time() - t2
                print(f"[AI] OpenRouter: '{ai_reply}' ({t_ai:.1f}s)")
            except Exception as e:
                print(f"[AI] OpenRouter error: {e}. Trying Hugging Face fallback...")
                try:
                    ai_reply = ask_huggingface(user_text, session["lang"])
                    if ai_reply:
                        t_ai = time.time() - t2
                        print(f"[AI] HF Fallback: '{ai_reply}' ({t_ai:.1f}s)")
                except Exception as hf_err:
                    print(f"[AI] Hugging Face fallback also failed: {hf_err}")

        if not ai_reply:
            ai_reply = f"I heard: {user_text}. AI offline."

        if not ai_reply:
            ai_reply = "Sorry, could you try again?"

        # Dynamic Language Detection in LLM output
        voice, lang_code = get_voice_for_text(ai_reply, session["lang"])
        session["lang"] = lang_code  # lock session to the detected language

        t_total = time.time() - t_start
        print(f"[TOTAL] /ask done in {t_total:.1f}s (STT:{t_stt:.1f}s + AI:{time.time()-t2:.1f}s)")

        return jsonify({
            "user_text": user_text,
            "ai_reply":  ai_reply,
            "audio_url": "",
            "video_url": ""
        }), 200

    except Exception as e:
        print(f"[ERROR] /ask: {e}")
        traceback.print_exc()
        return jsonify({"user_text": "", "ai_reply": "Server error."}), 200

@app.route("/speak", methods=["GET", "POST"])
def speak():
    try:
        t0 = time.time()
        if request.method == "GET":
            text = request.args.get("text", "").strip()
        else:
            text = request.data.decode("utf-8", errors="replace").strip()
            
        if not text:
            return "No text", 400

        print(f"[TTS] Generating: '{text}'")

        client_ip = request.remote_addr or "default"
        session = user_sessions.get(client_ip, {"lang": "en"})

        # Get the correct voice mapping
        voice, lang_code = get_voice_for_text(text, session["lang"])
        print(f"[TTS] Using voice: {voice}")

        # Create a temporary file path for the MP3 output
        tmp_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
        tmp_mp3.close()

        # Generate MP3 directly (reduces file size by 10x for ultra-fast downloads)
        if not generate_tts(text, tmp_mp3.name, voice=voice, out_format="mp3"):
            if os.path.exists(tmp_mp3.name):
                os.unlink(tmp_mp3.name)
            return "TTS failed", 500

        # Load generated MP3 bytes
        with open(tmp_mp3.name, "rb") as f:
            mp3_bytes = f.read()
            
        if os.path.exists(tmp_mp3.name):
            os.unlink(tmp_mp3.name)

        print(f"[TTS] {len(mp3_bytes)} bytes MP3 in {time.time()-t0:.1f}s")
        return Response(mp3_bytes, mimetype="audio/mpeg")

    except Exception as e:
        print(f"[ERROR] /speak: {e}")
        traceback.print_exc()
        return f"Error: {e}", 500

if __name__ == "__main__":
    print(f"\n{'='*42}")
    print(f"  ESP32 Voice AI (Hugging Face Cloud)")
    print(f"{'='*42}")
    print(f"  STT  : Whisper '{WHISPER_MODEL}'")
    print(f"  AI   : OpenRouter (with Graceful Fallback)")
    print(f"  TTS  : Edge TTS (Multilingual + Indian Languages)")
    print(f"{'='*42}\n")
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
