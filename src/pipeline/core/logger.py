import logging
from logging.handlers import RotatingFileHandler

from rich.console import Console
from rich.logging import RichHandler


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def setup_logging(
    level: str = "INFO",
    log_file: str = "pipeline.log"
) -> Console:

    console = Console()

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper()))
    root.handlers.clear()

    root.addHandler(
        RichHandler(
            console=console,
            show_time=True,
            rich_tracebacks=True,
            markup=True
        )
    )

    root.addHandler(
        RotatingFileHandler(
            log_file,
            maxBytes=10_000_000,
            backupCount=5,
            encoding="utf-8"
        )
    )

    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("great_expectations").setLevel(logging.WARNING)

    return console

