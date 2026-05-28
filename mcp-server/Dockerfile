FROM python:3.10-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install deps before copying source for better layer caching
COPY pyproject.toml ./
RUN pip install --no-cache-dir \
    "mcp>=1.27,<2" \
    "boto3>=1.34" \
    "pydantic>=2.7" \
    "psycopg2-binary>=2.9"

COPY harrier_mcp/ ./harrier_mcp/
RUN pip install --no-cache-dir -e "." --no-deps

ENV HARRIER_MCP_TRANSPORT=streamable-http
ENV HARRIER_MCP_HOST=0.0.0.0
ENV HARRIER_MCP_PORT=8000
ENV HARRIER_MCP_PATH=/mcp

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -sf http://localhost:8000/health || exit 1

CMD ["python", "-m", "harrier_mcp.server"]
