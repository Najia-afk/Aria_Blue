# Aria API — Multi-stage build
# Stage 1: Builder — install dependencies
FROM python:3.14-slim AS builder

WORKDIR /build

COPY stacks/brain/locks/aria-api.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Stage 2: Runtime — lean production image
FROM python:3.14-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tesseract-ocr \
    tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.14/site-packages /usr/local/lib/python3.14/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY src/api/ ./

# S-101: Non-root user for security
RUN addgroup --system --gid 1001 aria && \
    adduser --system --uid 1001 --ingroup aria aria && \
    chmod +x /app/entrypoint.sh && \
    chown -R aria:aria /app

USER aria

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
