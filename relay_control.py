import argparse
import sys
import time
from dataclasses import dataclass

try:
    import hid
except ImportError:
    print("Missing dependency: hidapi")
    print("Install with: pip install hidapi")
    sys.exit(1)


@dataclass(frozen=True)
class RelayDeviceInfo:
    index: int
    path: bytes
    serial_number: str
    manufacturer: str
    product: str

    @property
    def path_text(self) -> str:
        return self.path.decode("utf-8", errors="ignore")


class USBRelay:
    """
    Controller for one USBRelay4 device using hidapi.

    Use USBRelay(device_index=0) for the first relay device,
    USBRelay(device_index=1) for the second, or pass an HID path directly.
    """

    VID = 0x16C0
    PID = 0x05DF
    REPORT_LEN = 9

    CMD_ON = 0xFF
    CMD_OFF = 0xFD

    def __init__(self, device_index: int = 0, path: bytes | str | None = None):
        self.device_index = device_index
        self.path = self._normalize_path(path)
        self.device = None
        self.info: RelayDeviceInfo | None = None

    @staticmethod
    def _normalize_path(path: bytes | str | bytearray | memoryview | None) -> bytes | None:
        """Normalize various path types to bytes or return None.

        Accepts str, bytes, bytearray, and memoryview.
        """
        if path is None:
            return None
        if isinstance(path, bytes):
            return path
        if isinstance(path, str):
            return path.encode("utf-8")
        # handle bytearray and memoryview (and other bytes-like objects)
        try:
            return bytes(path)
        except Exception:
            return None

    @classmethod
    def list_devices(cls) -> list[RelayDeviceInfo]:
        devices = []
        for item in hid.enumerate(cls.VID, cls.PID):
            path = item.get("path")
            if not path:
                continue

            devices.append(
                RelayDeviceInfo(
                    index=0,
                    path=path,
                    serial_number=item.get("serial_number") or "",
                    manufacturer=item.get("manufacturer_string") or "",
                    product=item.get("product_string") or "",
                )
            )

        devices.sort(key=lambda device: device.path)
        return [
            RelayDeviceInfo(
                index=index,
                path=device.path,
                serial_number=device.serial_number,
                manufacturer=device.manufacturer,
                product=device.product,
            )
            for index, device in enumerate(devices)
        ]

    @property
    def is_connected(self) -> bool:
        return self.device is not None

    def open(self, silent: bool = False) -> bool:
        """Open the selected relay device. Returns True if successful."""
        if self.is_connected:
            return True

        try:
            devices = self.list_devices()
            if not devices:
                raise RuntimeError("No USB relay devices found")

            if self.path is not None:
                selected = next((device for device in devices if device.path == self.path), None)
                if selected is None:
                    raise RuntimeError("Relay path was not found")
            else:
                if self.device_index < 0 or self.device_index >= len(devices):
                    raise RuntimeError(
                        f"Relay index {self.device_index} is out of range. "
                        f"Found {len(devices)} device(s)."
                    )
                selected = devices[self.device_index]

            self.device = hid.device()
            self.device.open_path(selected.path)
            self.info = selected

            if not silent:
                print(
                    f"USB Relay connected: index={selected.index}, "
                    f"product={selected.product or 'unknown'}, path={selected.path_text}"
                )
            return True

        except Exception as exc:
            if not silent:
                print(f"Failed to open USB relay: {exc}")
            self.close()
            return False

    def close(self):
        if self.device:
            try:
                self.device.close()
            except Exception:
                pass
            finally:
                self.device = None
                self.info = None

    def turn_on(self, channel: int = 1) -> bool:
        return self._send_command(self.CMD_ON, channel)

    def turn_off(self, channel: int = 1) -> bool:
        return self._send_command(self.CMD_OFF, channel)

    def pulse(self, channel: int = 1, duration: float = 1.0) -> bool:
        if not self.turn_on(channel):
            return False
        time.sleep(duration)
        return self.turn_off(channel)

    def _send_command(self, command: int, channel: int) -> bool:
        if not self.device:
            return False

        if channel < 1:
            print(f"Invalid relay channel: {channel}")
            return False

        report = [0x00] * self.REPORT_LEN
        report[1] = command
        report[2] = channel

        try:
            result = self.device.send_feature_report(report)
            if result > 0:
                return True

            result = self.device.write(report)
            if result > 0:
                return True

            raise RuntimeError("HID send returned 0 or negative")

        except Exception as exc:
            print(f"HID command failed: {exc}")
            self.close()
            return False

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


class USBRelayManager:
    """Open and control every connected USBRelay device."""

    def __init__(self):
        self.relays: list[USBRelay] = []

    def open_all(self, silent: bool = False) -> int:
        self.close_all()
        devices = USBRelay.list_devices()

        for device in devices:
            relay = USBRelay(path=device.path)
            if relay.open(silent=silent):
                self.relays.append(relay)

        return len(self.relays)

    def get(self, relay_index: int) -> USBRelay | None:
        if relay_index < 0 or relay_index >= len(self.relays):
            return None
        return self.relays[relay_index]

    def turn_on(self, relay_index: int, channel: int = 1) -> bool:
        relay = self.get(relay_index)
        return relay.turn_on(channel) if relay else False

    def turn_off(self, relay_index: int, channel: int = 1) -> bool:
        relay = self.get(relay_index)
        return relay.turn_off(channel) if relay else False

    def pulse(self, relay_index: int, channel: int = 1, duration: float = 1.0) -> bool:
        relay = self.get(relay_index)
        return relay.pulse(channel, duration) if relay else False

    def close_all(self):
        for relay in self.relays:
            relay.close()
        self.relays = []

    def __enter__(self):
        self.open_all()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close_all()


def _print_devices() -> int:
    devices = USBRelay.list_devices()
    if not devices:
        print("No USB relay devices found.")
        return 1

    print(f"Found {len(devices)} USB relay device(s):")
    for device in devices:
        print(
            f"  [{device.index}] product={device.product or 'unknown'} "
            f"manufacturer={device.manufacturer or 'unknown'} "
            f"serial={device.serial_number or '<empty>'}"
        )
        print(f"      path={device.path_text}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Control one or more USBRelay4 devices.")
    parser.add_argument("command", nargs="?", default="list", choices=["list", "on", "off", "pulse", "test", "identify"])
    parser.add_argument("--device", type=int, default=0, help="Device index from the list command. Default: 0")
    parser.add_argument("--channel", type=int, default=1, help="Relay channel on the device. Default: 1")
    parser.add_argument("--channels", type=int, default=4, help="Number of channels to try for identify. Default: 4")
    parser.add_argument("--seconds", type=float, default=1.0, help="Pulse duration. Default: 1.0")
    parser.add_argument("--all", action="store_true", help="Run the command on all connected devices.")
    return parser


def _run_cli() -> int:
    args = _build_parser().parse_args()

    if args.command == "list":
        return _print_devices()

    if args.command == "identify":
        devices = USBRelay.list_devices()
        if not devices:
            print("No USB relay devices found.")
            return 1

        ok = True
        for device in devices:
            print(f"Device {device.index}: {device.path_text}")
            relay = USBRelay(path=device.path)
            if not relay.open(silent=True):
                print(f"  Could not open device {device.index}")
                ok = False
                continue

            try:
                for channel in range(1, args.channels + 1):
                    print(f"  Pulsing device={device.index}, channel={channel}")
                    if not relay.pulse(channel, args.seconds):
                        ok = False
                    time.sleep(0.5)
            finally:
                relay.close()

        return 0 if ok else 1

    if args.all:
        with USBRelayManager() as manager:
            if not manager.relays:
                print("No USB relay devices opened.")
                return 1

            ok = True
            for index in range(len(manager.relays)):
                if args.command == "on":
                    ok = manager.turn_on(index, args.channel) and ok
                elif args.command == "off":
                    ok = manager.turn_off(index, args.channel) and ok
                elif args.command in ("pulse", "test"):
                    ok = manager.pulse(index, args.channel, args.seconds) and ok
            return 0 if ok else 1

    with USBRelay(device_index=args.device) as relay:
        if not relay.is_connected:
            return 1

        if args.command == "on":
            ok = relay.turn_on(args.channel)
        elif args.command == "off":
            ok = relay.turn_off(args.channel)
        else:
            ok = relay.pulse(args.channel, args.seconds)

        print("OK" if ok else "FAILED")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_run_cli())
