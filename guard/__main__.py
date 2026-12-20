import argparse
from .site import DemoServer, export


def main():
    cli = argparse.ArgumentParser(description="Review synthetic sales handoffs.")
    cli.add_argument("--port", type=int, default=8787)
    cli.add_argument("--export", action="store_true", help="Refresh the offline demo.html")
    args = cli.parse_args()
    if args.export:
        export()
        return
    with DemoServer(args.port) as server:
        print(f"Handoff Guard is running at {server.origin}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
