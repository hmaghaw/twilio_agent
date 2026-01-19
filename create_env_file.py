import boto3
import json
from botocore.exceptions import ClientError
from pathlib import Path

PROD_TEMPLATE = """
# ===== Application Settings =====
ENVIRONMENT=production
DEBUG=True

# ===== API Keys =====
# OpenAI API Key (https://platform.openai.com/api-keys)
OPENAI_API_KEY=

# Twilio Credentials (https://console.twilio.com/)
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=

# ===== Server Configuration =====
# Base URL for the application
API_BASE_URL=https://api.polydial.com

TWILIO_URL=https://twilio-websocket.polydial.com

# Redis Configuration
REDIS_HOST=redis
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=

# ===== AI Models =====
#AI_MODEL=openai
AI_MODEL=gemini
#AI_MODEL=claude
#AI_MODEL=deepseek

TTS_ENGINE=elevenlabs          # ⚡ Fastest (0.68s) - DEFAULT
#TTS_ENGINE=amazon_polly
#TTS_ENGINE=openai_tts
#TTS_ENGINE=google_tts  << Not working
#TTS_ENGINE=gtts

STT_ENGINE=elevenlabs          # ⚡ Fastest (0.68s) - DEFAULT
#STT_ENGINE=openai_whisper      # 🎯 Most accurate (95%+)
#STT_ENGINE=deepgram            # ⚖️ Balanced (0.9s + 94%+)
#STT_ENGINE=gemini              # 💰 FREE tier
#STT_ENGINE=amazon_transcribe   # ☁️ AWS integration
#
#STT_ENGINE=whisper             # = openai_whisper
#STT_ENGINE=gemini_2.5_flash    # = gemini
#STT_ENGINE=elevenlabs_stt      # = elevenlabs
#STT_ENGINE=aws_transcribe

# OpenAI Model Configuration
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# Gemini Model Configuration
GOOGLE_API_KEY=gemini-2.5-flash
OPENAI_MODEL=gpt-4o-mini
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# Claud Model Configuration
ANTHROPIC_API_KEY=
OPENAI_MODEL=claude-3-5-sonnet-20241022
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# DeepSeek Model Configuration
DEEPSEEK_API_KEY=
OPENAI_MODEL=deepseek-chat
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# ELEVENLABS
ELEVENLABS_API_KEY=


# Authentication
JWT_SECRET_KEY=
"""

DEV_TEMPLATE = """
# ===== Application Settings =====
ENVIRONMENT=development
DEBUG=True

# Twilio Credentials (https://console.twilio.com/)
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=

# Ngrok Authentication (https://dashboard.ngrok.com/get-started/your-authtoken)
NGROK_AUTHTOKEN=

# ===== Server Configuration =====
# Base URL for the application
# If testing the locally
API_BASE_URL=http://localhost:5000
# If testing on prod database
#API_BASE_URL=https://api.polydial.com

TWILIO_URL=https://f28868b3be73.ngrok-free.app

# Redis Configuration
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=

# ===== AI Models =====
AI_MODEL=openai
#AI_MODEL=gemini
#AI_MODEL=claude
#AI_MODEL=deepseek

TTS_ENGINE=polly
STT_ENGINE=elevenlabs


# OpenAI Model Configuration
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# Gemini Model Configuration
GOOGLE_API_KEY=gemini-2.5-flash
OPENAI_MODEL=gpt-4o-mini
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# Claud Model Configuration
ANTHROPIC_API_KEY=
OPENAI_MODEL=claude-3-5-sonnet-20241022
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# DeepSeek Model Configuration
DEEPSEEK_API_KEY=
OPENAI_MODEL=deepseek-chat
DEFAULT_MAX_TOKENS=16384
DEFAULT_TEMPERATURE=0.7

# ELEVENLABS
ELEVENLABS_API_KEY=

# Authentication
JWT_SECRET_KEY=
"""

def create_env_from_template(secret_data, environment="production", output_file=".env"):
    """
    Create a .env file from a fixed template, filling in values from secret_data if available.

    Args:
        secret_data (dict): Secrets retrieved from AWS Secrets Manager or another source.
        output_file (str): Path to the .env file to create.
    """
    if environment == "production":
        template = PROD_TEMPLATE
    else:
        template = DEV_TEMPLATE
    lines = []
    for line in template.splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, sep, default_val = line.partition("=")
            key = key.strip()
            new_val = secret_data.get(key, default_val)
            lines.append(f"{key}={new_val}")
        else:
            # Keep comments and blank lines intact
            lines.append(line)

    Path(output_file).write_text("\n".join(lines))
    print(f"✅ .env file created at {output_file}")


def get_secret(secret_name, region_name="us-east-1"):
    """
    Retrieve a secret from AWS Secrets Manager.

    Args:
        secret_name (str): The name of the secret in Secrets Manager.
        region_name (str): The AWS region where the secret is stored.

    Returns:
        dict: The secret as a Python dictionary if JSON, otherwise a string.
    """
    # Create a Secrets Manager client
    client = boto3.client("secretsmanager", region_name=region_name)

    try:
        # Fetch the secret value
        response = client.get_secret_value(SecretId=secret_name)

        # Secrets can be either string or binary
        if "SecretString" in response:
            secret_value = response["SecretString"]
            try:
                return json.loads(secret_value)  # Return as dict if JSON
            except json.JSONDecodeError:
                return secret_value  # Return as raw string
        else:
            # Binary secret
            return response["SecretBinary"]

    except ClientError as e:
        print(f"Error retrieving secret '{secret_name}': {e}")
        raise

def write_env_from_secret(secret_data, env_file=".env"):
    """
    Writes secret key/value pairs to a .env file.

    Args:
        secret_data (dict | str): Secret data as dict or JSON string.
        env_file (str): Path to the .env file.
    """
    # Convert JSON string to dict if needed
    if isinstance(secret_data, str):
        try:
            secret_data = json.loads(secret_data)
        except json.JSONDecodeError:
            raise ValueError("Secret data must be a dict or valid JSON string")

    if not isinstance(secret_data, dict):
        raise ValueError("Secret data must be a dictionary")

    # Create .env file content
    lines = [f"{key}={value}" for key, value in secret_data.items()]

    # Write to file
    Path(env_file).write_text("\n".join(lines))
    print(f"✅ .env file created at: {env_file}")


if __name__ == "__main__":
    import sys
    
    # Default values
    environment = "production"
    output_file = ".env"
    
    # Check for command line arguments
    if len(sys.argv) > 1:
        env_arg = sys.argv[1].lower()
        if env_arg in ["production", "prod"]:
            environment = "production"
            print("Using production environment configuration")
        elif env_arg in ["development", "dev"]:
            print("Using development environment configuration")
        else:
            print(f"Warning: Unknown environment '{env_arg}'. Using development environment by default.")
    else:
        print("No environment specified. Using development environment by default.")
    
    # Get secrets and create .env file
    try:
        if environment == "production":
            secret_name = "prod/polydial/keys"
        else:
            secret_name = "dev/polydial/keys"
        
        # First try to get the secret from AWS
        try:
            secret_data = get_secret(secret_name)
            print(f"✅ Successfully retrieved secrets from AWS")
        except Exception as e:
            print(f"⚠️  Could not retrieve secrets from AWS: {e}")
            print("⚠️  Using empty secrets. Please update the .env file manually.")
            secret_data = {}
            
        create_env_from_template(secret_data, environment, output_file)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
