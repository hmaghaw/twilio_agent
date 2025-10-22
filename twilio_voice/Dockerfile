FROM python:3.9-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first
COPY twilio_voice/requirements.txt ./twilio_requirements.txt

# Install Python dependencies (including gunicorn)
RUN pip install --no-cache-dir \
    -r twilio_requirements.txt \
    langid==1.1.6 \
    python-dotenv \
    gunicorn

# Copy the rest of the app
COPY . .

# Environment variables
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# Force Gunicorn to always bind to 0.0.0.0
ENV GUNICORN_CMD_ARGS="--bind 0.0.0.0:8000 --workers 4 --threads 2 --worker-class gthread --timeout 120 --preload --log-level info"

EXPOSE 8000

# Run the app
CMD ["gunicorn", "twilio_voice.main:app"]
