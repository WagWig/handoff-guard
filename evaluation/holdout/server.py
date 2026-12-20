"""Serve the fixed holdout in its own process, with no tools to change datasets."""

from guard.mcp_server import build_server

from .inputs import inputs


if __name__ == "__main__":
    build_server(inputs()).run(transport="stdio")
