# Use Python 3.11 slim image for smaller size
FROM debian:stable-slim as nsjail-builder

RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    make \
    git \
    pkg-config \
    flex \
    bison \
    libprotobuf-dev \
    protobuf-compiler \
    libnl-route-3-dev \
    libnl-genl-3-dev \
    libcap-dev \
    && rm -rf /var/lib/apt/lists/*

RUN git clone https://github.com/google/nsjail.git /tmp/nsjail \
    && cd /tmp/nsjail \
    && make \
    && strip nsjail \
    && mv nsjail /nsjail

FROM python:3.11-slim

# Runtime libs for nsjail and healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    libprotobuf-dev \
    libnl-route-3-dev \
    libnl-genl-3-dev \
    libcap2 \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=nsjail-builder /nsjail /usr/local/bin/nsjail

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app.py .

# Expose port
EXPOSE 8080

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# Run the application (requires --privileged or appropriate capabilities for nsjail)
CMD ["python3", "app.py"]
