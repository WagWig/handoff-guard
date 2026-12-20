import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .site import DemoServer, export


def read_queue(path):
    """Validate the JSON fields before loading a custom synthetic queue."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    for table, fields, timestamp in (
        ("deals", ("id", "name", "owner", "region", "updated"), "updated"),
        ("deliveries", ("deal_id", "target", "at", "stage", "detail"), "at"),
    ):
        if not isinstance(data, dict) or not isinstance(data.get(table), list):
            raise ValueError(f"Expected a {table} array.")
        for index, row in enumerate(data[table]):
            where = f"{table}[{index}]"
            if not isinstance(row, dict):
                raise ValueError(f"{where} must be an object.")
            for field in fields:
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ValueError(f"{where}.{field} must be a nonempty string.")
            for field in (("amount", "version") if table == "deals" else ("version",)):
                if type(row.get(field)) is not int or abs(row[field]) >= 2**53:
                    raise ValueError(f"{where}.{field} must be a safe integer.")
            try:
                instant = datetime.strptime(row[timestamp], "%Y-%m-%dT%H:%M:%SZ")
                if instant.isoformat() + "Z" != row[timestamp]:
                    raise ValueError
            except ValueError:
                raise ValueError(f"{where}.{timestamp} must use YYYY-MM-DDTHH:MM:SSZ.") from None
    return data


def main():
    cli = argparse.ArgumentParser(description="Review synthetic sales handoffs.")
    cli.add_argument("--port", type=int, default=8787)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--export", action="store_true", help="Refresh the offline demo.html")
    mode.add_argument("--agent", action="store_true", help="Enable on-demand local MCP investigations")
    cli.add_argument("--model-port", type=int, default=8941, help="Local llama.cpp port for --agent")
    mode.add_argument("--data", type=Path, metavar="FILE",
                      help="Serve a synthetic queue matching guard/fixtures.json")
    args = cli.parse_args()
    if args.export:
        export()
        return
    try:
        data = read_queue(args.data) if args.data else None
        if args.agent:
            from importlib.util import find_spec
            if not find_spec("mcp"):
                cli.error("Install requirements-mcp.txt before using --agent.")
            if not 1 <= args.model_port <= 65535 or args.model_port == args.port:
                cli.error("Choose a separate local model port between 1 and 65535.")
        server = DemoServer(args.port, data=data, agent_port=args.model_port if args.agent else None)
    except (OSError, ValueError, sqlite3.IntegrityError) as exc:
        cli.error(str(exc))
    with server:
        print(f"Handoff Guard is running at {server.origin}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
