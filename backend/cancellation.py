"""A command-scoped checkpoint shared by synchronous filesystem helpers."""
from contextvars import ContextVar

current = ContextVar("current_cancel_event", default=None)


def checkpoint():
    event = current.get()
    if event is not None and event.is_set():
        raise InterruptedError("Stopped at your request.")
