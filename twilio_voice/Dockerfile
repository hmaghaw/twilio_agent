FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc python3-dev curl && apt-get install -y ffmpeg && rm -rf /var/lib/apt/lists/*

COPY twilio_voice/requirements.txt ./twilio_requirements.txt

RUN pip install --no-cache-dir -r twilio_requirements.txt --upgrade\
    langid==1.1.6 python-dotenv gunicorn uvicorn "mcp[cli]" elevenlabs && pip install google-generativeai

COPY . .

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["sh", "-c", "gunicorn twilio_voice.main:app --bind 0.0.0.0:8000 --workers 4 --threads 2 --worker-class uvicorn.workers.UvicornWorker --timeout 120 --preload --log-level info"]