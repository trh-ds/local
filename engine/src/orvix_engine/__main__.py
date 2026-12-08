"""Entry point the shell runs: python -m orvix_engine. Stdout carries only the ready line."""

import logging
import socket
import sys
from logging.handlers import RotatingFileHandler

import uvicorn

from orvix_core.settings import Settings
from orvix_engine.app import create_app


def main() -> None:
    settings = Settings()  # pyright: ignore[reportCallIssue]  (fields come from ORVIX_* env)
    logs = settings.data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stderr),
            RotatingFileHandler(logs / "engine.log", maxBytes=5_000_000, backupCount=3),
        ],
    )
    # Bind before serving so the port in the ready line is already accepting connections.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port: int = sock.getsockname()[1]
    config = uvicorn.Config(
        create_app(settings, ready_port=port), log_config=None, timeout_graceful_shutdown=5
    )
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
