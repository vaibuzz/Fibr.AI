FROM python:3.12-slim

WORKDIR /app

# Install Python dependencies first — separate layer for Docker cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy all application code (includes alembic/, app/, alembic.ini)
COPY . .

# Make both entrypoints executable
RUN chmod +x entrypoint.sh worker-entrypoint.sh

# Default command: backend API server
# Worker overrides this with: command: ["./worker-entrypoint.sh"]
CMD ["./entrypoint.sh"]
