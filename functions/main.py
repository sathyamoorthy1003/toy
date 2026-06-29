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
import flask
from flask import request, jsonify, Response
import edge_tts
from firebase_functions import https_fn, options_fn
from firebase_admin import initialize_app

initialize_app()

# Load Whisper model from the local bundled file
current_dir = os.path.dirname(os.path.abspath(__file__))
model_path = os.path.join(current_dir, "base.en.pt")

print(f"[INIT] Loading Whisper from {model_path}...")
whisper_model = whisper.load_model(model_path)
print("[INIT] Whisper ready.")

# ─── Configuration ────────────────────────────────────────────────────
DEFAULT_API_KEY = "YOUR_OPENROUTER_API_KEY_HERE"
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", DEFAULT_API_KEY)

app = flask.Flask(__name__)

# ======================================================================
#  Edge TTS — Cloud speech synthesis
# ======================================================================
async def generate_edge_tts_async(text, output_mp3):
    # Normalize curly single quotes
    safe_text = text.replace("’", "'").replace("‘", "'")
    if len(safe_text) > 10000:
        safe_text = safe_text[:9997] + "..."
    
    # en-US-GuyNeural is a very natural-sounding male voice.
    # We increase the rate to +40% to speak quickly for the voice assistant.
    communicate = edge_tts.Communicate(safe_text, "en-US-GuyNeural", rate="+40%")
    await communicate.save(output_mp3)

def generate_tts(text, output_wav):
    try:
        # Create a temporary MP3 file path
        fd, tmp_mp3 = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        
        # Run the async edge-tts generator
        asyncio.run(generate_edge_tts_async(text, tmp_mp3))
        
        # Convert MP3 to 8kHz, mono, 16-bit PCM WAV using the pre-installed system ffmpeg
        subprocess.run([
            "ffmpeg", "-y",
            "-i", tmp_mp3,
            "-ar", "8000",
            "-ac", "1",
            "-f", "wav",
            output_wav
        ], check=True, capture_output=True)
        
        # Clean up temp MP3
        if os.path.exists(tmp_mp3):
            os.unlink(tmp_mp3)
            
        return os.path.exists(output_wav) and os.path.getsize(output_wav) > 44
    except Exception as e:
        print(f"[TTS] Error: {e}")
        return False

# ======================================================================
#  Ask OpenRouter
# ======================================================================
def ask_openrouter(user_text):
    API_URL = "https://openrouter.ai/api/v1/chat/completions"

    # Inject live date/time
    current_time_str = time.strftime('%A, %B %d, %Y %I:%M %p')
    system_prompt = (
        f"You are a helpful voice assistant. Current date and time is {current_time_str}. "
        "Reply in one short, natural sentence only. However, if the user explicitly asks for "
        "a story, joke, or explanation, you may reply with a longer, more detailed response matching their request. "
        "Do not use markdown. If asked about real-time information (like live sports scores or "
        "current weather) that you do not know, briefly state that you do not have live search capability."
    )

    # Sequence of standard instruct-only free models
    models_to_try = [
        "deepseek/deepseek-r1:free",
        "meta-llama/llama-3.3-70b-instruct:free",
        "google/gemma-4-31b-it:free",
        "qwen/qwen3-next-80b-a3b-instruct:free",
        "meta-llama/llama-3.2-3b-instruct:free",
        "liquid/lfm-2.5-1.2b-instruct:free"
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
                    import re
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

# ======================================================================
#  HTTP Route Mappings
# ======================================================================
@app.route("/")
def home():
    return "ESP32 Voice AI (Cloud) — POST /ask, POST /speak", 200

# Support both relative /ask and prefix /voice_ai_server/ask paths for flexibility
@app.route("/ask", methods=["POST"])
@app.route("/voice_ai_server/ask", methods=["POST"])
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

        # Ask OpenRouter
        t2 = time.time()
        try:
            ai_reply = ask_openrouter(user_text)
            t_ai = time.time() - t2
            print(f"[AI] '{ai_reply}' ({t_ai:.1f}s)")
        except Exception as e:
            print(f"[AI] OpenRouter error: {e}")
            ai_reply = f"I heard: {user_text}. AI offline."

        if not ai_reply:
            ai_reply = "Sorry, could you try again?"

        t_total = time.time() - t_start
        print(f"[TOTAL] /ask done in {t_total:.1f}s (STT:{t_stt:.1f}s + AI:{time.time()-t2:.1f}s)")

        return jsonify({
            "user_text": user_text,
            "ai_reply":  ai_reply
        }), 200

    except Exception as e:
        print(f"[ERROR] /ask: {e}")
        traceback.print_exc()
        return jsonify({"user_text": "", "ai_reply": "Server error."}), 200

@app.route("/speak", methods=["POST"])
@app.route("/voice_ai_server/speak", methods=["POST"])
def speak():
    try:
        t0 = time.time()
        text = request.data.decode("utf-8", errors="replace").strip()
        if not text:
            return "No text", 400

        print(f"[TTS] Generating: '{text}'")

        # Create a temporary file path for the WAV output
        tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp_wav.close()

        if not generate_tts(text, tmp_wav.name):
            if os.path.exists(tmp_wav.name):
                os.unlink(tmp_wav.name)
            return "TTS failed", 500

        # Load generated WAV
        audio_np, sr = sf.read(tmp_wav.name, dtype="float32")
        if os.path.exists(tmp_wav.name):
            os.unlink(tmp_wav.name)

        if audio_np.ndim > 1:
            audio_np = audio_np.mean(axis=1)

        # Normalize volume
        peak = np.max(np.abs(audio_np))
        if peak > 0:
            audio_np = audio_np / peak * 0.98

        wav_io = io.BytesIO()
        sf.write(wav_io, audio_np, 8000, format="WAV", subtype="PCM_16")
        wav_io.seek(0)
        wav_bytes = wav_io.read()

        print(f"[TTS] {len(wav_bytes)} bytes in {time.time()-t0:.1f}s")
        return Response(wav_bytes, mimetype="audio/wav")

    except Exception as e:
        print(f"[ERROR] /speak: {e}")
        traceback.print_exc()
        return f"Error: {e}", 500

# ======================================================================
#  Firebase Cloud Function Wrapping
# ======================================================================
# Deploy as a 2nd-gen Cloud Function with 2GB RAM and 120s timeout
@https_fn.on_request(memory=2048, timeout_sec=120)
def voice_ai_server(req: https_fn.Request) -> https_fn.Response:
    return https_fn.Response.from_flask(app, req)
