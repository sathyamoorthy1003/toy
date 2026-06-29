---
title: Voice Ai Server
emoji: 🎙️
colorFrom: indigo
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
license: mit
---

# ESP32 Voice AI Assistant Backend

This is the Hugging Face Space Docker container for hosting the ESP32 Voice AI Assistant backend.

## Features
- **Speech-to-Text**: Whisper `base.en`
- **Text-to-Speech**: Microsoft Edge TTS (natural English male voice) converted to 8kHz mono 16-bit PCM WAV.
- **AI Engine**: OpenRouter Free tier fallback sequence.
