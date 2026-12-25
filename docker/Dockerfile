# Obserwator Docker image: REST API and MCP over HTTP (/mcp); "/" redirects to the API page /api/v1/docs/.
# The web GUI is a server of its own (obserwator gui serve, extra gui), not in this image.
FROM python:3.12-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Set working directory
WORKDIR /app

# Install system dependencies; git fetches Tuga, a dependency given by its repository
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl git \
    && rm -rf /var/lib/apt/lists/*

# Copy the package (pyproject.toml names README.md and LICENSE); the image holds
# no data: reference data and the store are mounted by docker-compose.yml
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/

# REST API server with the MCP extra (/mcp needs OBSERWATOR_MCP_ENABLED=true) and
# the store's series (pyarrow), for the service `jobs` of docker-compose.yml too
RUN pip install --no-cache-dir ".[api,mcp,store]"

# Create non-root user
RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Run the application (one worker: MCP sessions live in the process). uvicorn keeps
# no log of its own: the app writes Nogat's logs to $NOGAT_STATE_DIR/obserwator/logs
# and prints only its lifecycle records (Nogat DEV-12.7, DEV-12.8). The app learns the
# port from its setting, so both name it
ENV OBSERWATOR_PORT=8000
CMD ["uvicorn", "obserwator.api.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--log-level", "warning"]
