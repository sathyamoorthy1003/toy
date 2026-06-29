// =====================================================================
// ESP32-S3 — Voice AI (STT + TTS)
// =====================================================================
// FLOW:
//   1st Press -> MIC ON  (recording starts)
//   2nd Press -> MIC OFF -> send to server -> transcribe
//                        -> show text on OLED
//                        -> speak text through MAX98357A speaker
//
// PINS:
//   BUTTON        -> GPIO 0
//   OLED SDA      -> GPIO 8
//   OLED SCL      -> GPIO 9
//   MIC WS        -> GPIO 4
//   MIC SCK       -> GPIO 5
//   MIC SD        -> GPIO 6
//   SPEAKER BCLK  -> GPIO 15
//   SPEAKER LRC   -> GPIO 16
//   SPEAKER DOUT  -> GPIO 17
// =====================================================================

#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ILI9341.h>
#include <Adafruit_SSD1306.h>
#include <driver/i2s_std.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>
#include <SPI.h>
#include <SD.h>
#include <FS.h>
#include <JPEGDEC.h>
#include "Audio.h"

i2s_chan_handle_t rx_handle = NULL;

// ─── SD Card (SPI) ────────────────────────────────────────────────────
#define SD_CS   14
#define SD_MOSI 11
#define SD_SCK  12
#define SD_MISO 13

// ─── WiFi ─────────────────────────────────────────────────────────────
const char* ssid         = "AUSTUDENT";
const char* password     = "4592cdef0912";
const char* askURL   = "https://sathya1003-voice.hf.space/ask";
const char* speakURL = "https://sathya1003-voice.hf.space/speak";

// ─── TFT Display (ILI9341 SPI - HSPI/SPI3 Bus) ────────────────────────
#define TFT_CS   10
#define TFT_DC   7
#define TFT_RST  21
#define TFT_MOSI 18
#define TFT_SCK  19
#define TFT_MISO 20

SPIClass tftSPI(HSPI);
Adafruit_ILI9341 tft = Adafruit_ILI9341(&tftSPI, TFT_DC, TFT_CS, TFT_RST);

// ─── OLED Display (SSD1306 I2C) ───────────────────────────────────────
#define SCREEN_WIDTH  128
#define SCREEN_HEIGHT  64
#define OLED_RESET     -1
#define OLED_ADDRESS  0x3C
#define OLED_SDA       8
#define OLED_SCL       9

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);

// ─── Button ───────────────────────────────────────────────────────────
#define BUTTON_PIN  0

// ─── INMP441 Mic ──────────────────────────────────────────────────────
#define I2S_WS    4
#define I2S_SCK   5
#define I2S_SD    6
#define MIC_PORT  I2S_NUM_0

// ─── MAX98357A Speaker ────────────────────────────────────────────────
#define SPK_BCLK  15
#define SPK_LRC   16
#define SPK_DOUT  17

// ─── Audio Buffer for Mic Recording ───────────────────────────────────
#define SAMPLE_RATE     16000
#define MAX_RECORD_SEC  20 // Reduced to 20s to free 1.28MB PSRAM and prevent heap exhaustion crashes
#define MAX_PCM_SIZE    (SAMPLE_RATE * MAX_RECORD_SEC * 2)
#define MAX_WAV_SIZE    (MAX_PCM_SIZE + 44)

uint8_t* wavBuffer   = NULL;
uint32_t recordedPCM = 0;

// ─── State ────────────────────────────────────────────────────────────
bool isRecording = false;

// ─── AI Result ────────────────────────────────────────────────────────
struct AskResult {
  String userText;
  String aiReply;
  String audioUrl;
  String videoUrl;
};

// ─── MJPEG Video Player State ─────────────────────────────────────────
#define MJPEG_BUFFER_SIZE (1024 * 60)
uint8_t *mjpeg_buf = NULL;
File videoFile;
JPEGDEC jpeg;
Audio audio; // Instantiate Audio library on default I2S Port 0 (stable for playback)

// ─── Wolle Audio Callback for diagnostics ─────────────────────────────
void audio_info(const char *info) {
  Serial.print("[Wolle Audio] ");
  Serial.println(info);
}

bool isPlaying = false;
unsigned long lastFrameTime = 0;
const int fps = 25;
const int frameDelay = 1000 / fps;

// ======================================================================
//  TFT Screen Helpers (2.8" SPI 320x240 Landscape)
// ======================================================================
void tftTopBar(String title) {
  tft.fillRect(0, 0, 320, 32, tft.color565(48, 63, 159));
  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(2);
  int x = (320 - (title.length() * 12)) / 2;
  tft.setCursor(max(0, x), 8);
  tft.print(title);
}

void showScreen(String title, String line1, String line2 = "", String line3 = "") {
  // TFT
  tft.fillScreen(ILI9341_BLACK);
  tft.drawRect(0, 0, 320, 240, tft.color565(100, 100, 100)); // Border
  tftTopBar(title);
  tft.setTextColor(ILI9341_GREEN);
  tft.setTextSize(2);
  tft.setCursor(15, 60);
  tft.print(line1);
  tft.setTextColor(ILI9341_WHITE);
  tft.setCursor(15, 100);
  tft.print(line2);
  tft.setCursor(15, 140);
  tft.print(line3);
  
  // OLED
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print(title);
  display.drawFastHLine(0, 10, 128, SSD1306_WHITE);
  display.setCursor(0, 15);
  display.println(line1);
  display.println(line2);
  display.println(line3);
  display.display();
}

void showText(String title, String text) {
  // TFT
  tft.fillScreen(ILI9341_BLACK);
  tft.drawRect(0, 0, 320, 240, tft.color565(100, 100, 100));
  tftTopBar(title);
  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(2);
  tft.setCursor(10, 50);
  tft.setTextWrap(true);
  String tftText = text;
  if (tftText.length() > 300) tftText = tftText.substring(0, 297) + "...";
  tft.println(tftText);
  
  // OLED
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print(title);
  display.drawFastHLine(0, 10, 128, SSD1306_WHITE);
  display.setCursor(0, 15);
  display.setTextWrap(true);
  String oledText = text;
  if (oledText.length() > 60) oledText = oledText.substring(0, 57) + "...";
  display.println(oledText);
  display.display();
}

void showRecording(int sec) {
  // TFT
  tft.fillScreen(ILI9341_BLACK);
  tft.drawRect(0, 0, 320, 240, ILI9341_RED); // Red border for recording
  tftTopBar("  RECORDING...");
  tft.setTextColor(ILI9341_RED);
  tft.setTextSize(4);
  tft.setCursor(30, 80);
  tft.print("REC ");
  tft.print(sec);
  tft.print("s");
  tft.setTextColor(ILI9341_WHITE);
  tft.setTextSize(2);
  tft.setCursor(30, 180);
  tft.print("Press button to STOP");
  
  // OLED
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print("RECORDING...");
  display.drawFastHLine(0, 10, 128, SSD1306_WHITE);
  display.setCursor(10, 20);
  display.setTextSize(2);
  display.print("REC ");
  display.print(sec);
  display.print("s");
  display.setTextSize(1);
  display.setCursor(0, 48);
  display.print("Press button to stop");
  display.display();
}

void showSpeaking(String text) {
  // TFT
  tft.fillScreen(ILI9341_BLACK);
  tft.drawRect(0, 0, 320, 240, tft.color565(0, 188, 212)); // Cyan border for speaking
  tftTopBar("  SPEAKING...");
  tft.setTextColor(tft.color565(0, 229, 255));
  tft.setTextSize(2);
  tft.setCursor(10, 50);
  tft.setTextWrap(true);
  String tftText = text;
  if (tftText.length() > 250) tftText = tftText.substring(0, 247) + "...";
  tft.println(tftText);
  
  // OLED
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print("SPEAKING...");
  display.drawFastHLine(0, 10, 128, SSD1306_WHITE);
  display.setCursor(0, 15);
  display.setTextWrap(true);
  String oledText = text;
  if (oledText.length() > 60) oledText = oledText.substring(0, 57) + "...";
  display.println(oledText);
  display.display();
}

// ======================================================================
//  WAV Header Writer for Recording
// ======================================================================
void writeWavHeader(uint8_t* buf, uint32_t dataSize) {
  uint32_t fileSize = dataSize + 36;
  memcpy(buf,      "RIFF", 4);
  *(uint32_t*)(buf + 4)  = fileSize;
  memcpy(buf + 8,  "WAVE", 4);
  memcpy(buf + 12, "fmt ", 4);
  *(uint32_t*)(buf + 16) = 16;
  *(uint16_t*)(buf + 20) = 1;
  *(uint16_t*)(buf + 22) = 1;
  *(uint32_t*)(buf + 24) = SAMPLE_RATE;
  *(uint32_t*)(buf + 28) = SAMPLE_RATE * 2;
  *(uint16_t*)(buf + 32) = 2;
  *(uint16_t*)(buf + 34) = 16;
  memcpy(buf + 36, "data", 4);
  *(uint32_t*)(buf + 40) = dataSize;
}

// ======================================================================
//  Init Microphone (I2S_NUM_0) using the new Standard I2S Driver API
// ======================================================================
void initMic() {
  i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
  esp_err_t err = i2s_new_channel(&chan_cfg, NULL, &rx_handle);
  if (err != ESP_OK) {
    Serial.printf("[INIT] i2s_new_channel failed: %d\n", err);
    return;
  }

  i2s_std_config_t std_cfg = {
      .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(SAMPLE_RATE),
      .slot_cfg = {
          .data_bit_width = I2S_DATA_BIT_WIDTH_32BIT, // Read full 32-bit slot width
          .slot_bit_width = I2S_SLOT_BIT_WIDTH_32BIT, // INMP441 uses 32-bit slots
          .slot_mode = I2S_SLOT_MODE_STEREO,         // Use stereo mode to generate correct clock timing
          .slot_mask = I2S_STD_SLOT_LEFT,            // Extract Left channel only
          .ws_width = 32,
          .ws_pol = false,
          .bit_shift = true,                         // MSB/I2S data shift
          .left_align = false,
          .big_endian = false,
          .bit_order_lsb = false,
      },
      .gpio_cfg = {
          .mclk = I2S_GPIO_UNUSED,
          .bclk = (gpio_num_t)I2S_SCK,
          .ws = (gpio_num_t)I2S_WS,
          .dout = I2S_GPIO_UNUSED,
          .din = (gpio_num_t)I2S_SD,
          .invert_flags = {
              .mclk_inv = false,
              .bclk_inv = false,
              .ws_inv = false,
          },
      },
  };

  err = i2s_channel_init_std_mode(rx_handle, &std_cfg);
  if (err != ESP_OK) {
    Serial.printf("[INIT] i2s_channel_init_std_mode failed: %d\n", err);
    return;
  }

  err = i2s_channel_enable(rx_handle);
  if (err != ESP_OK) {
    Serial.printf("[INIT] i2s_channel_enable failed: %d\n", err);
  } else {
    Serial.println("[INIT] Microphone initialized successfully via new standard I2S driver.");
  }
}

// ======================================================================
//  Record one sample into buffer using the new Standard I2S Driver API
// ======================================================================
void recordChunk() {
  if (recordedPCM >= MAX_PCM_SIZE) return;
  int32_t i2sBuf[128];
  size_t bytesRead = 0;
  
  esp_err_t err = i2s_channel_read(rx_handle, i2sBuf, sizeof(i2sBuf), &bytesRead, pdMS_TO_TICKS(100));
  if (err != ESP_OK || bytesRead == 0) {
    return;
  }
  
  static float last_x = 0;
  static float last_y = 0;
  const float alpha = 0.995f;
  
  int samplesRead = bytesRead / 4;
  for (int i = 0; i < samplesRead; i++) {
    if (recordedPCM >= MAX_PCM_SIZE) break;
    
    float x = (float)i2sBuf[i];
    float y = x - last_x + alpha * last_y;
    last_x = x;
    last_y = y;
    
    float amplified = (y / 65536.0f) * 6.0f;
    
    if (amplified > 32767.0f) amplified = 32767.0f;
    else if (amplified < -32768.0f) amplified = -32768.0f;
    
    int16_t pcm16 = (int16_t)amplified;
    
    uint8_t* pcmPtr = wavBuffer + 44 + recordedPCM;
    memcpy(pcmPtr, &pcm16, 2);
    recordedPCM += 2;
  }
}

// ======================================================================
//  Send WAV to /ask — get user_text + ai_reply from Gemini
// ======================================================================
AskResult sendAndAsk() {
  AskResult res;
  res.userText = "";
  res.aiReply  = "ERROR";

  if (WiFi.status() != WL_CONNECTED) {
    res.aiReply = "No WiFi!";
    return res;
  }

  writeWavHeader(wavBuffer, recordedPCM);
  uint32_t totalSize = recordedPCM + 44;

  showScreen("THINKING...", "Asking Gemini AI,", "please wait...");
  Serial.printf("[HTTP] Sending %d bytes to /ask...\n", totalSize);

  WiFiClientSecure client;
  client.setInsecure();
  HTTPClient http;
  http.begin(client, askURL);
  http.addHeader("Content-Type", "audio/wav");
  http.setTimeout(60000); // AI can take time

  int code = http.POST(wavBuffer, totalSize);
  Serial.printf("[HTTP] Code: %d\n", code);

  if (code <= 0) {
    res.aiReply = "Send failed";
    http.end();
    return res;
  }

  String payload = http.getString();
  http.end();
  Serial.println("[HTTP] Response: " + payload);

  DynamicJsonDocument doc(2048);
  if (deserializeJson(doc, payload)) {
    res.aiReply = "JSON error";
    return res;
  }

  res.userText = doc["user_text"].as<String>();
  res.aiReply  = doc["ai_reply"].as<String>();
  if (doc.containsKey("audio_url")) {
    res.audioUrl = doc["audio_url"].as<String>();
  } else {
    res.audioUrl = "";
  }
  if (doc.containsKey("video_url")) {
    res.videoUrl = doc["video_url"].as<String>();
  } else {
    res.videoUrl = "";
  }
  res.userText.trim();
  res.aiReply.trim();
  res.audioUrl.trim();
  res.videoUrl.trim();

  if (res.aiReply.length() == 0) res.aiReply = "No reply from AI";
  return res;
}

// ======================================================================
//  Send text to server, receive TTS WAV, play through speaker
// ======================================================================
void fetchAndPlayTTS(String text) {
  Serial.println("[DEBUG] fetchAndPlayTTS entered");
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[DEBUG] fetchAndPlayTTS: No WiFi!");
    return;
  }

  showSpeaking(text);
  Serial.println("[DEBUG] showSpeaking done");
  Serial.println("[TTS] Fetching speech for: " + text);

  delay(300); // Small gap after transcription request

  WiFiClientSecure client;
  client.setInsecure();
  HTTPClient http;
  http.begin(client, speakURL);
  http.addHeader("Content-Type", "text/plain");
  http.setTimeout(60000);

  Serial.println("[DEBUG] Sending POST request for TTS...");
  int code = http.POST(text);
  Serial.printf("[TTS] HTTP Code: %d\n", code);

  if (code != 200) {
    Serial.println("[TTS] Failed. Code: " + String(code));
    http.end();
    return;
  }

  int contentLen = http.getSize();
  Serial.printf("[TTS] Audio size: %d bytes\n", contentLen);

  if (contentLen <= 44) {
    Serial.println("[TTS] Audio too small, skipping.");
    http.end();
    return;
  }

  Serial.println("[DEBUG] Opening /temp_tts.mp3 for writing...");
  File file = SD.open("/temp_tts.mp3", FILE_WRITE);
  if (!file) {
    Serial.println("[TTS] Failed to open /temp_tts.mp3 for writing");
    http.end();
    return;
  }

  Serial.println("[DEBUG] Streaming TTS response to file...");
  int written = http.writeToStream(&file);
  file.close();
  http.end();
  Serial.printf("[TTS] Wrote %d bytes to SD. Playing...\n", written);

  // Play using Wolle Audio
  audio.connecttoFS(SD, "/temp_tts.mp3");
  Serial.println("[DEBUG] audio.connecttoFS started");
  while (audio.isRunning()) {
    audio.loop();
    if (digitalRead(BUTTON_PIN) == LOW) {
      audio.stopSong();
      while (digitalRead(BUTTON_PIN) == LOW) delay(10);
      break;
    }
  }
  Serial.println("[TTS] Playback done.");
}

// ======================================================================
//  Play WAV from SD Card using Wolle Audio
// ======================================================================
void playWavFromSD(String filename) {
  String filepath = "/" + filename;
  if (!filepath.endsWith(".wav")) {
    filepath += ".wav";
  }
  
  Serial.println("[SD] Playing file: " + filepath);
  showScreen("  PLAYING...", "Playing from SD:", filename);
  
  audio.connecttoFS(SD, filepath.c_str());
  while (audio.isRunning()) {
    audio.loop();
    if (digitalRead(BUTTON_PIN) == LOW) {
      audio.stopSong();
      while (digitalRead(BUTTON_PIN) == LOW) delay(10);
      break;
    }
  }
  Serial.println("[SD] Playback done.");
}

// ======================================================================
//  JPEGDEC Callback for drawing MJPEG video frames
// ======================================================================
int JPEGDraw(JPEGDRAW *pDraw) {
  tft.startWrite();
  tft.setAddrWindow(pDraw->x, pDraw->y, pDraw->iWidth, pDraw->iHeight);
  tft.writePixels(pDraw->pPixels, pDraw->iWidth * pDraw->iHeight);
  tft.endWrite();
  return 1;
}

// ======================================================================
//  Scan folder and play the first MJPEG video + matching WAV audio
// ======================================================================
void playVideoFromFolder(String folderPath) {
  if (!folderPath.startsWith("/")) {
    folderPath = "/" + folderPath;
  }
  
  Serial.println("[SD] Opening folder: " + folderPath);
  File root = SD.open(folderPath);
  if (!root || !root.isDirectory()) {
    Serial.println("[SD] Directory not found: " + folderPath);
    showScreen("ERROR", "Folder not found:", folderPath);
    delay(2000);
    return;
  }
  
  String videoName = "";
  File file = root.openNextFile();
  while (file) {
    if (!file.isDirectory()) {
      String name = String(file.name());
      if (name.endsWith(".mjpeg")) {
        videoName = name;
        break;
      }
    }
    file = root.openNextFile();
  }
  root.close();
  
  if (videoName == "") {
    Serial.println("[SD] No .mjpeg file found in " + folderPath);
    showScreen("ERROR", "No video found in", folderPath);
    delay(2000);
    return;
  }
  
  // Make sure we have the full path for videoName
  String videoPath = videoName;
  if (!videoPath.startsWith("/")) {
    if (folderPath.endsWith("/")) {
      videoPath = folderPath + videoPath;
    } else {
      videoPath = folderPath + "/" + videoPath;
    }
  }
  
  String audioPath = videoPath;
  audioPath.replace(".mjpeg", ".wav");
  
  Serial.println("[SD] Found Video: " + videoPath);
  Serial.println("[SD] Target Audio: " + audioPath);
  
  videoFile = SD.open(videoPath);
  if (!videoFile) {
    Serial.println("[SD] Failed to open video file: " + videoPath);
    showScreen("ERROR", "Video open fail:", videoPath);
    delay(2000);
    return;
  }
  
  isPlaying = true;
  tft.fillScreen(ILI9341_BLACK);
  
  // Show status on OLED
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);
  display.setCursor(0, 0);
  display.print("PLAYING...");
  display.drawFastHLine(0, 10, 128, SSD1306_WHITE);
  display.setCursor(0, 20);
  display.println(folderPath);
  display.setCursor(0, 45);
  display.println("Press button to STOP");
  display.display();
  
  // Start I2S speaker audio via Wolle Audio
  if (SD.exists(audioPath)) {
    audio.connecttoFS(SD, audioPath.c_str());
  } else {
    Serial.println("[SD] No audio WAV file found, playing silent video.");
  }
  
  int bytesInBuf = 0;
  bytesInBuf = videoFile.read(mjpeg_buf, MJPEG_BUFFER_SIZE);
  lastFrameTime = millis();
  
  while (isPlaying) {
    audio.loop();
    
    int frameStartIdx = -1;
    int frameEndIdx = -1;
    
    // Find JPEG frame boundaries (SOI = 0xFFD8, EOI = 0xFFD9)
    for (int i = 0; i < bytesInBuf - 1; i++) {
      if (mjpeg_buf[i] == 0xFF) {
        if (mjpeg_buf[i + 1] == 0xD8) {
          frameStartIdx = i;
        } else if (mjpeg_buf[i + 1] == 0xD9) {
          frameEndIdx = i + 1;
          if (frameStartIdx != -1) break;
        }
      }
    }
    
    if (frameStartIdx != -1 && frameEndIdx != -1) {
      int frameSize = frameEndIdx - frameStartIdx + 1;
      
      // Control frame rate
      while (millis() - lastFrameTime < frameDelay) {
        audio.loop();
        if (digitalRead(BUTTON_PIN) == LOW) {
          isPlaying = false;
          break;
        }
      }
      lastFrameTime = millis();
      
      if (isPlaying) {
        if (jpeg.openRAM(mjpeg_buf + frameStartIdx, frameSize, JPEGDraw)) {
          int x = (tft.width() - jpeg.getWidth()) / 2;
          int y = (tft.height() - jpeg.getHeight()) / 2;
          jpeg.decode(x, y, 0); 
          jpeg.close();
        }
        
        int remaining = bytesInBuf - (frameEndIdx + 1);
        if (remaining > 0) {
          memmove(mjpeg_buf, mjpeg_buf + frameEndIdx + 1, remaining);
        }
        
        int toRead = MJPEG_BUFFER_SIZE - remaining;
        if (toRead > 0) {
          int actuallyRead = videoFile.read(mjpeg_buf + remaining, toRead);
          bytesInBuf = remaining + actuallyRead;
          if (actuallyRead == 0 && remaining == 0) isPlaying = false;
        } else {
          bytesInBuf = remaining;
        }
      }
      
    } else {
      if (bytesInBuf < MJPEG_BUFFER_SIZE) {
        int actuallyRead = videoFile.read(mjpeg_buf + bytesInBuf, MJPEG_BUFFER_SIZE - bytesInBuf);
        if (actuallyRead == 0) isPlaying = false;
        bytesInBuf += actuallyRead;
      } else {
        memmove(mjpeg_buf, mjpeg_buf + 1, MJPEG_BUFFER_SIZE - 1);
        bytesInBuf--;
      }
    }
    
    // Stop playback if both file and audio are done
    if (!audio.isRunning() && !videoFile.available() && bytesInBuf == 0) {
      isPlaying = false;
    }
    
    // Check stop button
    if (digitalRead(BUTTON_PIN) == LOW) {
      isPlaying = false;
      audio.stopSong();
      while (digitalRead(BUTTON_PIN) == LOW) {
        delay(10);
      }
    }
  }
  
  videoFile.close();
  audio.stopSong();
  
  // Show completion screen
  showScreen("READY", "Video Finished!", "Press to speak again.");
}

// ======================================================================
//  SETUP
// ======================================================================
void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== ESP32-S3 Voice AI (STT + TTS) ===");

  pinMode(BUTTON_PIN, INPUT_PULLUP);

  // Initialize OLED (I2C)
  Wire.begin(OLED_SDA, OLED_SCL);
  if (!display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDRESS)) {
    Serial.println("[WARN] OLED SSD1306 not found at 0x3C");
  } else {
    Serial.println("[INIT] OLED SSD1306 initialized successfully.");
    display.clearDisplay();
    display.display();
  }

  // Initialize ILI9341 TFT SPI Bus & Display (VSPI/SPI3 Bus)
  tftSPI.begin(TFT_SCK, TFT_MISO, TFT_MOSI, TFT_CS);
  tft.begin();
  tft.setRotation(3); // 320x240 landscape mode
  tft.fillScreen(ILI9341_BLACK);

  // Allocate buffer for Mic Recording (try PSRAM first, fallback to internal RAM)
  wavBuffer = (uint8_t*) ps_malloc(MAX_WAV_SIZE);
  if (wavBuffer) {
    Serial.println("[INIT] Allocated WAV buffer in PSRAM.");
  } else {
    Serial.println("[WARN] PSRAM allocation failed, trying internal RAM...");
    wavBuffer = (uint8_t*) malloc(MAX_WAV_SIZE);
    if (wavBuffer) {
      Serial.println("[INIT] Allocated WAV buffer in internal RAM.");
    } else {
      showScreen("ERROR", "Memory allocation", "failed!");
      while (true);
    }
  }

  // Allocate buffer for MJPEG Video Player
  mjpeg_buf = (uint8_t*) ps_malloc(MJPEG_BUFFER_SIZE);
  if (mjpeg_buf) {
    Serial.println("[INIT] Allocated MJPEG buffer in PSRAM.");
  } else {
    Serial.println("[WARN] PSRAM allocation failed, trying internal RAM...");
    mjpeg_buf = (uint8_t*) malloc(MJPEG_BUFFER_SIZE);
    if (mjpeg_buf) {
      Serial.println("[INIT] Allocated MJPEG buffer in internal RAM.");
    } else {
      showScreen("ERROR", "MJPEG memory allocation", "failed!");
      while (true);
    }
  }

  // WiFi
  showScreen("WIFI...", "Connecting to:", ssid);
  WiFi.begin(ssid, password);
  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 30) {
    delay(500); tries++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    showScreen("WIFI OK!", WiFi.localIP().toString(), "Ready!");
    Serial.println("[WiFi] Connected: " + WiFi.localIP().toString());
  } else {
    showScreen("WIFI FAIL", "Check credentials");
    delay(3000);
  }

  delay(1000);

  // Initialize SD Card with power-up delay and retry loop
  Serial.println("[INIT] Initializing SD Card...");
  SPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  
  bool sdMounted = false;
  for (int retry = 0; retry < 5; retry++) {
    if (SD.begin(SD_CS)) {
      sdMounted = true;
      Serial.printf("[SD] Mounted successfully on attempt %d.\n", retry + 1);
      break;
    }
    Serial.printf("[SD] Mount attempt %d failed, retrying...\n", retry + 1);
    delay(300);
  }

  if (!sdMounted) {
    Serial.println("SD Fail");
    tft.fillScreen(ILI9341_RED);
    tft.setTextColor(ILI9341_WHITE);
    tft.setTextSize(2);
    tft.setCursor(10, 10);
    tft.println("SD Fail");

    display.clearDisplay();
    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);
    display.setCursor(0, 0);
    display.println("SD Fail");
    display.display();
    while (true);
  }

  // Init mic
  initMic();
  
  // Init speaker via Wolle Audio
  audio.setPinout(SPK_BCLK, SPK_LRC, SPK_DOUT);
  audio.setVolume(21); // Set to maximum volume (0-21 range)

  showScreen("READY", "Press button", "to speak");
  Serial.println("[READY] Press button to record.");
}

bool downloadFile(String url, String path) {
  Serial.print("[DOWNLOAD] Downloading: ");
  Serial.print(url);
  Serial.print(" -> ");
  Serial.println(path);

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[DOWNLOAD] WiFi not connected!");
    return false;
  }

  WiFiClientSecure client;
  client.setInsecure();
  HTTPClient http;
  http.begin(client, url);
  http.setTimeout(120000); // 2 minutes timeout for slow downloads
  
  int code = http.GET();
  if (code != 200) {
    Serial.printf("[DOWNLOAD] Failed, HTTP code: %d\n", code);
    http.end();
    return false;
  }

  File file = SD.open(path, FILE_WRITE);
  if (!file) {
    Serial.println("[DOWNLOAD] Failed to open file for writing: " + path);
    http.end();
    return false;
  }

  int written = http.writeToStream(&file);
  file.close();
  http.end();

  Serial.printf("[DOWNLOAD] Wrote %d bytes to %s\n", written, path.c_str());
  return (written > 0);
}

// ======================================================================
//  Process STT query results (AI vs SD Card playback)
// ======================================================================
void handleAIResponse(AskResult ar) {
  Serial.println("[DEBUG] handleAIResponse entered");
  showText("  YOU SAID:", ar.userText);
  Serial.println("[DEBUG] showText YOU SAID done");
  delay(800);

  String userLower = ar.userText;
  userLower.toLowerCase();

  if (ar.videoUrl.length() > 0 && ar.audioUrl.length() > 0) {
    Serial.println("[VIDEO] Internet video stream URLs detected!");
    showScreen("DOWNLOADING...", "Downloading video &", "audio from YouTube...");
    
    if (!SD.exists("/youtube")) {
      SD.mkdir("/youtube");
    }
    
    bool video_ok = downloadFile(ar.videoUrl, "/youtube/video.mjpeg");
    bool audio_ok = downloadFile(ar.audioUrl, "/youtube/video.wav");
    
    if (video_ok && audio_ok) {
      Serial.println("[VIDEO] Download successful. Playing local `/youtube`...");
      playVideoFromFolder("/youtube");
    } else {
      Serial.println("[VIDEO ERROR] Download failed.");
      showScreen("ERROR", "Download failed!", "Check WiFi/SD Card");
      delay(2000);
    }
  } else if (ar.audioUrl.length() > 0) {
    Serial.println("[SONG] Streaming from: " + ar.audioUrl);
    showScreen("PLAYING...", "Streaming song:", ar.aiReply);
    audio.connecttohost(ar.audioUrl.c_str());
    while (audio.isRunning()) {
      audio.loop();
      if (digitalRead(BUTTON_PIN) == LOW) {
        audio.stopSong();
        while (digitalRead(BUTTON_PIN) == LOW) delay(10);
        break;
      }
    }
    Serial.println("[SONG] Done.");
  } else if (userLower.indexOf("adventure") >= 0) {
    Serial.println("[DEBUG] Command: adventure");
    playVideoFromFolder("/adventure");
  } else if (userLower.indexOf("moral") >= 0 || userLower.indexOf("model") >= 0) {
    Serial.println("[DEBUG] Command: moral");
    playVideoFromFolder("/moral");
  } else if (userLower.indexOf("play") >= 0) {
    Serial.println("[DEBUG] Command: play");
    String filename = "music";
    if (userLower.indexOf("story") >= 0) {
      filename = "story";
    } else if (userLower.indexOf("alarm") >= 0 || userLower.indexOf("beep") >= 0) {
      filename = "alarm";
    }
    playWavFromSD(filename);
  } else {
    Serial.println("[DEBUG] Command: regular AI");
    showText("  AI REPLY:", ar.aiReply);
    Serial.println("[DEBUG] showText AI REPLY done");
    delay(500);

    fetchAndPlayTTS(ar.aiReply);
  }

  // Back to ready
  showScreen("READY", "Press to speak", "again...");
  Serial.println("[READY] Done.");
}

// ======================================================================
//  LOOP
// ======================================================================
unsigned long recStart    = 0;
int           lastSecShown = -1;

void loop() {
  // ── Button pressed ──────────────────────────────────────────────────
  if (digitalRead(BUTTON_PIN) == LOW) {
    delay(50);
    if (digitalRead(BUTTON_PIN) == LOW) {
      while (digitalRead(BUTTON_PIN) == LOW) delay(10);
      delay(100);

      if (!isRecording) {
        // START recording
        isRecording   = true;
        recordedPCM   = 0;
        recStart      = millis();
        lastSecShown  = -1;
        showRecording(0);
        Serial.println("[REC] Started.");

      } else {
        // STOP recording
        isRecording = false;
        Serial.printf("[REC] Stopped. %d bytes PCM.\n", recordedPCM);

        AskResult ar = sendAndAsk();
        Serial.println("[YOU]  " + ar.userText);
        Serial.println("[AI]   " + ar.aiReply);

        handleAIResponse(ar);
      }
    }
  }

  // ── While recording ──────────────────────────────────────────────────
  if (isRecording) {
    recordChunk();

    int elapsed = (millis() - recStart) / 1000;
    if (elapsed != lastSecShown) {
      lastSecShown = elapsed;
      showRecording(elapsed);
    }

    // Auto-stop at 60 seconds
    if (recordedPCM >= MAX_PCM_SIZE) {
      isRecording = false;
      AskResult ar = sendAndAsk();
      handleAIResponse(ar);
    }
  }
}
