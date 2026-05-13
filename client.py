import argparse
import asyncio
import json

import websockets


DEFAULT_HOST = "10.29.30.39"
DEFAULT_PORT = 5555
DEFAULT_DOOR = "door_a"


def resolve_client_host(host: str) -> str:
    if host in {"0.0.0.0", "", "*"}:
        return "127.0.0.1"
    return host


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Door control WebSocket client")
    parser.add_argument("--host", help=f"Server host. Default: {DEFAULT_HOST}")
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Server port. Default: {DEFAULT_PORT}",
    )
    parser.add_argument(
        "--door",
        nargs="+",
        default=[DEFAULT_DOOR],
        help="One or more door names to send to the server",
    )
    parser.add_argument(
        "--action",
        default="pulse",
        choices=["on", "off", "pulse"],
        help="Command to send. Default: pulse",
    )
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="Number of times to send the command",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Delay between repeated commands",
    )
    return parser


async def send_command(uri: str, door: str, action: str):
    payload = {"door": door, "action": action}
    async with websockets.connect(uri) as websocket:
        await websocket.send(json.dumps(payload, ensure_ascii=False))
        response = json.loads(await websocket.recv())
        print(json.dumps(response, ensure_ascii=False, indent=2))


async def main():
    args = build_parser().parse_args()

    host = resolve_client_host(args.host or DEFAULT_HOST)
    uri = f"ws://{host}:{args.port}"

    for index in range(args.repeat):
        for door in args.door:
            await send_command(uri, door, args.action)
        if index < args.repeat - 1:
            await asyncio.sleep(args.delay)


if __name__ == "__main__":
    asyncio.run(main())
