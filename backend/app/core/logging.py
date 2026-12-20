import logging
import sys

from pythonjsonlogger.json import JsonFormatter

logger = logging.getLogger("fintrack")


def configure_logging(*, debug: bool) -> None:
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
