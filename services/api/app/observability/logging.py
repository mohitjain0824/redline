"""PII-free logs: every record passes through the redactor before any handler writes it."""

import logging
import threading

from app.guardrails.pii import redact

FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
# Uvicorn's loggers have their own handlers and do not reach the root's.
LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
WITHHELD = "[withheld: the log redactor failed]"
# Attributes every record has; anything else was passed as `extra=` and may carry text too.
STANDARD = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime", "color_message"}


def _no_query(value: str) -> str:
    """A request's query string is free text the user typed, and encoding hides names: drop it."""
    path, mark, _ = value.partition("?")
    return f"{path}?..." if mark and path.startswith("/") else value


class PiiRedactingFilter(logging.Filter):
    """Masks personal data in a record's message, traceback and stack. Attach it to handlers."""

    def __init__(self) -> None:
        super().__init__()
        self._busy = threading.local()
        self._formatter = logging.Formatter()

    def filter(self, record: logging.LogRecord) -> bool:
        # A record shared by several handlers is redacted once. Records logged while redacting come
        # from Presidio itself and carry no user data.
        if getattr(record, "pii_redacted", False) or getattr(self._busy, "active", False):
            return True
        self._busy.active = True
        try:
            self._redact(record)
        except Exception as err:  # never write what could not be checked
            record.msg, record.args = f"{WITHHELD} ({type(err).__name__})", ()
            record.exc_info = record.exc_text = record.stack_info = None
        finally:
            self._busy.active = False
        record.pii_redacted = True
        return True

    def _redact(self, record: logging.LogRecord) -> None:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple):
            # Uvicorn's formatter unpacks the arguments, so they are masked one by one.
            record.args = tuple(redact(_no_query(a)) if isinstance(a, str) else a for a in record.args)
        else:
            record.msg, record.args = redact(record.getMessage()), ()
        record.__dict__.pop("color_message", None)  # uvicorn's second, unredacted copy
        for key, value in list(vars(record).items()):
            if key not in STANDARD and isinstance(value, str):
                setattr(record, key, redact(value))
        if record.exc_info:
            record.exc_text = redact(self._formatter.formatException(record.exc_info))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)


_filter = PiiRedactingFilter()


def configure_logging() -> None:
    """Log to stderr at INFO if nothing is set up yet, and redact on every handler.

    Safe to call again; call it after anything that adds a handler.
    """
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO, format=FORMAT)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per model call is noise
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
    for name in LOGGERS:
        for handler in logging.getLogger(name).handlers:
            if _filter not in handler.filters:
                handler.addFilter(_filter)
