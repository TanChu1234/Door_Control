FROM python:3.10-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV DOOR_CONFIG_PATH=/app/door_config.json

RUN apt-get update && apt-get install -y \
    gcc \
    libhidapi-hidraw0 \
    libhidapi-libusb0 \
    libusb-1.0-0-dev \
    libudev-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY relay_control.py .
COPY server.py .
COPY door_config.json .

EXPOSE 5555

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import socket; s=socket.socket(); s.connect(('localhost', 5555)); s.close()" || exit 1

CMD ["python", "-u", "server.py"]
