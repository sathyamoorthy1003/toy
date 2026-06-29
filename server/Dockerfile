# Use a lightweight python image
FROM python:3.11-slim

# Install system dependencies (ffmpeg and build tools)
RUN apt-get update && apt-get install -y \
    ffmpeg \
    git \
    build-essential \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set up a working directory
WORKDIR /app

# Copy requirements and install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create cache directory for Whisper and set permissions
RUN mkdir -p /cache && chmod 777 /cache
# Pre-download Whisper model during build phase to avoid cold starts
ENV NUMBA_CACHE_DIR=/tmp/numba_cache
RUN python -c "import whisper; whisper.load_model('base.en', download_root='/cache')"

# Copy the rest of the application files
COPY . .

# Expose the port Hugging Face Spaces listens on
EXPOSE 7860

# Run the server
CMD ["python", "server.py"]
