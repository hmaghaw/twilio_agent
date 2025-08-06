FROM python:3.9-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    python3-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy only requirements first to leverage Docker cache
COPY twilio_voice/requirements.txt ./twilio_requirements.txt

# Install Python dependencies
RUN pip install --no-cache-dir \
    -r twilio_requirements.txt \
    langid==1.1.6 \
    python-dotenv  # Ensure python-dotenv is installed

# Copy the application code
COPY . .

# Set environment variables
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# Expose the port the app runs on
EXPOSE 8000

# Command to run the application
CMD ["python", "twilio_voice/main.py"]
