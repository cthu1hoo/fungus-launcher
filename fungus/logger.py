#!/usr/bin/python3
"""Centralised logging configuration for Fungus Launcher.

Installs a single console handler on the **root** logger, writing to
stderr so stdout stays clean for pipes.  All submodules obtain their
logger via ``get_logger(name)``; the handler is created exactly once,
on the first call to either ``get_logger`` or ``set_level``.

The handler must live on the root logger and nowhere else.  Attaching it
to the first named logger that happens to be created means every other
module propagates to a handler-less root, and its ``INFO``/``DEBUG``
records are dropped (only ``WARNING`` and above reach the
``logging.lastResort`` handler, without our format).

Usage::

    from fungus.logger import get_logger, set_level
    log = get_logger(__name__)
    log.info("something happened")
    log.debug("verbose details")
    log.error("something went wrong: %s", exc)

    # Enable debug output from the CLI::

    set_level(logging.DEBUG)
"""

import logging
import sys

_handler: logging.Handler | None = None

_FORMAT = "[%(name)s] %(levelname)s %(message)s"


def _ensure_handler() -> logging.Handler:
    """Return the shared stderr handler, installing it on the root logger once."""
    global _handler

    if _handler is None:
        _handler = logging.StreamHandler(sys.stderr)
        _handler.setFormatter(logging.Formatter(_FORMAT))
        logging.root.addHandler(_handler)

    return _handler


def set_level(level: int) -> None:
    """Set the minimum logging level for all loggers.

    Installs the handler if it has not yet been created, then sets
    both the root logger and the handler to *level*.
    """
    handler = _ensure_handler()

    logging.root.setLevel(level)
    handler.setLevel(level)


def get_logger(name: str | None = None) -> logging.Logger:
    """Return the logger named *name*, ensuring the shared handler exists.

    The logger itself is left at ``NOTSET`` so it inherits its level from
    the root logger; the handler's own level is what gates output, and
    ``-v``/``--verbose`` raises it to ``DEBUG`` via :func:`set_level`.
    """
    _ensure_handler()
    return logging.getLogger(name)
