# Use a lightweight Python base image
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Copy requirements
COPY ../requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy MCP server code
COPY . /app

# Expose port 7000
EXPOSE 7000

# Environment variables
ENV MCP_HOST=0.0.0.0
ENV MCP_PORT=7000
ENV DEBUG=false

# Start the MCP WebSocket server
CMD ["python", "restaurant_mcp_ws_server.py"]
