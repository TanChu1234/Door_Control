import asyncio
import json
import logging
import os
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

import websockets

from relay_control import USBRelay


LOG_LEVEL = os.environ.get("DOOR_LOG_LEVEL", "INFO").upper()
LOG_DIR = Path(os.environ.get("DOOR_LOG_DIR", Path(__file__).with_name("logs")))
LOG_FILE = os.environ.get("DOOR_LOG_FILE", "door-control.log")
LOG_MAX_BYTES = int(os.environ.get("DOOR_LOG_MAX_BYTES", str(5 * 1024 * 1024)))
LOG_BACKUP_COUNT = int(os.environ.get("DOOR_LOG_BACKUP_COUNT", "5"))


def configure_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / LOG_FILE
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")

    root_logger = logging.getLogger()
    root_logger.setLevel(LOG_LEVEL)
    root_logger.handlers.clear()

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)


configure_logging()
logger = logging.getLogger(__name__)


class HealthCheckFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return not any(
            text in msg
            for text in (
                "connection open",
                "connection rejected",
                "connection closed",
                "opening handshake failed",
                "server listening",
            )
        )


for log_name in ("websockets", "websockets.server"):
    logging.getLogger(log_name).addFilter(HealthCheckFilter())


CONFIG_PATH = Path(os.environ.get("DOOR_CONFIG_PATH", Path(__file__).with_name("door_config.json")))
SUPPORTED_ACTIONS = ("on", "off", "pulse")
LEGACY_COMMANDS = {"1": "on", "0": "off", "2": "pulse"}


@dataclass(frozen=True)
class DoorSpec:
    name: str
    device: int
    pulse_seconds: float


def load_config(path: Path = CONFIG_PATH) -> dict:
    with path.open("r", encoding="utf-8") as file_obj:
        return json.load(file_obj)


class RelayMaster:
    def __init__(self, config: dict):
        self.config = config
        self.doors = self._load_doors(config.get("doors", {}))
        self.relays = {
            device: USBRelay(device_index=device)
            for device in self._device_indexes()
        }
        self.pulse_tasks: dict[str, asyncio.Task] = {}

    def _load_doors(self, raw_doors: dict) -> dict[str, DoorSpec]:
        doors: dict[str, DoorSpec] = {}
        for name, data in raw_doors.items():
            doors[name] = DoorSpec(
                name=name,
                device=int(data.get("device", 0)),
                pulse_seconds=float(data.get("pulse_seconds", 2.0)),
            )

        if not doors:
            raise ValueError("No doors configured in door_config.json")

        return doors

    @staticmethod
    def _error_response(error: str, **extra) -> dict:
        return {"ok": False, "error": error, **extra}

    @staticmethod
    def _success_response(door: DoorSpec, action: str) -> dict:
        return {
            "ok": True,
            "door": door.name,
            "action": action,
            "device": door.device,
        }

    def _device_indexes(self) -> set[int]:
        return {door.device for door in self.doors.values()}

    def _default_door(self) -> str:
        return next(iter(self.doors))

    def _get_relay(self, device_index: int) -> USBRelay:
        relay = self.relays.get(device_index)
        if relay is None:
            relay = USBRelay(device_index=device_index)
            self.relays[device_index] = relay
        return relay

    async def _ensure_relay(self, device_index: int) -> bool:
        relay = self._get_relay(device_index)
        if relay.is_connected:
            return True

        opened = await asyncio.to_thread(relay.open, True)
        if not opened:
            logger.error("Relay device is offline: device=%s", device_index)
        return opened

    async def _monitor_relays(self):
        last_heartbeat = 0.0
        while True:
            statuses = []
            for device_index in sorted(self._device_indexes()):
                relay = self._get_relay(device_index)
                if not relay.is_connected:
                    await asyncio.to_thread(relay.open, True)
                status = "CONNECTED" if relay.is_connected else "DISCONNECTED"
                statuses.append(f"device={device_index}:{status}")

            now = asyncio.get_running_loop().time()
            if now - last_heartbeat > 1800:
                logger.info("Hardware heartbeat: %s", ", ".join(statuses))
                last_heartbeat = now

            await asyncio.sleep(5)

    async def _turn_on(self, door: DoorSpec) -> bool:
        if not await self._ensure_relay(door.device):
            return False
        return await asyncio.to_thread(self._get_relay(door.device).turn_on)

    async def _turn_off(self, door: DoorSpec) -> bool:
        if not await self._ensure_relay(door.device):
            return False
        return await asyncio.to_thread(self._get_relay(door.device).turn_off)

    async def _finish_pulse(self, door: DoorSpec) -> bool:
        try:
            await asyncio.sleep(door.pulse_seconds)
            return await self._turn_off(door)
        except asyncio.CancelledError:
            await self._turn_off(door)
            raise
        except Exception as exc:
            logger.error("Pulse error for %s: %s", door.name, exc)
            self._get_relay(door.device).close()
            return False

    async def _start_pulse(self, door: DoorSpec) -> bool:
        success = await self._turn_on(door)
        if not success:
            return False

        logger.info(
            "Door pulse started: door=%s device=%s seconds=%s",
            door.name,
            door.device,
            door.pulse_seconds,
        )
        self.pulse_tasks[door.name] = asyncio.create_task(self._finish_pulse(door))
        return True

    async def _cancel_pulse(self, door_name: str):
        task = self.pulse_tasks.get(door_name)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def _parse_request(self, message: str) -> tuple[str, str]:
        cmd = message.strip()

        try:
            payload = json.loads(cmd)
        except json.JSONDecodeError:
            payload = None

        if isinstance(payload, dict):
            door_name = str(payload.get("door", self._default_door())).strip()
            action = str(payload.get("action", "")).strip().lower()
            return door_name, action

        if cmd in LEGACY_COMMANDS:
            return self._default_door(), LEGACY_COMMANDS[cmd]

        raise ValueError("Invalid request format")

    async def _send_json(self, websocket, payload: dict):
        await websocket.send(json.dumps(payload, ensure_ascii=False))

    async def handle_client(self, websocket):
        try:
            async for message in websocket:
                try:
                    door_name, action = self._parse_request(message)
                except ValueError as exc:
                    await self._send_json(
                        websocket,
                        self._error_response(str(exc), supported_actions=SUPPORTED_ACTIONS),
                    )
                    continue

                door = self.doors.get(door_name)
                if door is None:
                    await self._send_json(
                        websocket,
                        self._error_response(
                            f"Unknown door: {door_name}",
                            doors=sorted(self.doors),
                        ),
                    )
                    continue

                await self._cancel_pulse(door.name)

                if action == "on":
                    success = await self._turn_on(door)
                elif action == "off":
                    success = await self._turn_off(door)
                elif action == "pulse":
                    success = await self._start_pulse(door)
                else:
                    await self._send_json(
                        websocket,
                        self._error_response(
                            f"Invalid action: {action}",
                            supported_actions=SUPPORTED_ACTIONS,
                        ),
                    )
                    continue

                if success:
                    logger.info(
                        "Command success: door=%s action=%s device=%s",
                        door.name,
                        action,
                        door.device,
                    )
                    await self._send_json(websocket, self._success_response(door, action))
                else:
                    logger.error(
                        "Command failed: door=%s action=%s device=%s",
                        door.name,
                        action,
                        door.device,
                    )
                    self._get_relay(door.device).close()
                    await self._send_json(
                        websocket,
                        self._error_response(
                            "Relay command failed",
                            door=door.name,
                            action=action,
                            device=door.device,
                        ),
                    )
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as exc:
            logger.error("Connection error: %s", exc)

    async def start(self):
        host = self.config.get("host", "0.0.0.0")
        port = int(self.config.get("port", 5555))
        monitor = asyncio.create_task(self._monitor_relays())

        try:
            async with websockets.serve(self.handle_client, host, port):
                logger.info("WebSocket server started on ws://%s:%s", host, port)
                await asyncio.Future()
        finally:
            monitor.cancel()
            for door_name in list(self.pulse_tasks):
                await self._cancel_pulse(door_name)
            for relay in self.relays.values():
                relay.close()


if __name__ == "__main__":
    print("=" * 50)
    print("Door Control WebSocket Server")
    print("=" * 50)
    asyncio.run(RelayMaster(load_config()).start())
