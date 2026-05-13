# Docker Guide

Image name:

```text
chunhattan120101/door-control-server:latest
```

## 1. Build Image

Build image from source code:

```powershell
docker build --provenance=false -t door-control-server:latest .
```

Build and tag for Docker Hub:

```powershell
docker build --provenance=false -t door-control-server:latest -t chunhattan120101/door-control-server:latest .
```

## 2. Push To Docker Hub

Login first if needed:

```powershell
docker login
```

Push image:

```powershell
docker push chunhattan120101/door-control-server:latest
```

Verify image on Docker Hub:

```powershell
docker buildx imagetools inspect chunhattan120101/door-control-server:latest
```

## 3. Pull On Another Machine

Pull image:

```
docker pull chunhattan120101/door-control-server:latest
```

## 4. Prepare Config File

Recommended: keep `door_config.json` on the host machine and mount it into the container.

Linux path:

```text
nano /home/infiniq/door_config.json
```

Example config:

```json
{
  "host": "0.0.0.0",
  "port": 5555,
  "doors": {
    "door_a": {
      "device": 0,
      "pulse_seconds": 5.0
    },
    "door_b": {
      "device": 1,
      "pulse_seconds": 5.0
    }
  }
}
```

Inside the container, the server reads config from:

```text
/app/door_config.json
```

## 5. Run With docker run

Linux:

```bash
docker run -d --name door-control -p 5555:5555 --privileged -v /dev:/dev -v "$PWD/door_config.json:/app/door_config.json:ro" -v "$PWD/logs:/app/logs" -e DOOR_LOG_DIR=/app/logs --log-opt max-size=10m --log-opt max-file=3 chunhattan120101/door-control-server:latest
```

```Example

sudo docker run -d --name door-control --privileged \
  -p 5555:5555 \
  -v /dev:/dev \
  -e TZ=Asia/Ho_Chi_Minh \
  -e DOOR_LOG_DIR=/app/logs \
  -e DOOR_LOG_MAX_BYTES=5242880 \
  -e DOOR_LOG_BACKUP_COUNT=5 \
  -v /home/infiniq/door_config.json:/app/door_config.json:ro \
  -v /home/infiniq/logs:/app/logs \
  --log-opt max-size=10m \
  --log-opt max-file=3 \
  chunhattan120101/door-control-server:latest
```
## 5.1 Log Rotation

The server now writes logs to both stdout and a rotating file.

App log environment variables:

```text
DOOR_LOG_DIR=/app/logs
DOOR_LOG_FILE=door-control.log
DOOR_LOG_MAX_BYTES=5242880
DOOR_LOG_BACKUP_COUNT=5
DOOR_LOG_LEVEL=INFO
```

Example rotated files:

```text
logs/door-control.log
logs/door-control.log.1
logs/door-control.log.2
```

Docker container logs are separate from the app log file, so `--log-opt max-size=10m --log-opt max-file=3` is also recommended.

## 6. Remove old docker image

sudo docker stop door-control
sudo docker rm door-control

## 7. Run With Docker Compose

Use `docker-compose.yml`:

```powershell
docker compose up -d
```

If you already pulled the image and do not want to build locally:

```powershell
docker compose up -d --no-build
```

Stop:

```powershell
docker compose down
```

## 8. Watch Logs

With Docker Compose:

```powershell
sudo docker logs -f door-control
```

With `docker run` container:

```powershell
docker logs -f door-control
```

## 9. Test Server

From another terminal:

```powershell
python client.py --door door_a --action pulse
```

Multiple doors:

```powershell
python client.py --door door_a door_b --action pulse
```

## 10. Check Config Inside Container

```powershell
docker exec door-control cat /app/door_config.json
```

With Docker Compose:

```powershell
docker compose exec door-control cat /app/door_config.json
```

## 11. Check USB Relay Inside Container

```powershell
docker compose exec door-control python relay_control.py list
```

If the result is:

```text
No USB relay devices found.
```

the container cannot access the USB relay.

## 12. Important USB Note

Docker USB relay control works best on a Linux host because USB HID devices appear as `/dev/hidraw*`.

On Docker Desktop for Windows, the container usually cannot access Windows USB HID devices directly. If relay trigger is required on Windows, the most reliable option is to run the server directly on Windows:

```powershell
conda activate door_control
python server.py
```

Then test:

```powershell
python client.py --door door_a --action pulse
```
