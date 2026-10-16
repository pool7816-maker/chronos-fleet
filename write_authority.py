"""Installed write channels. No database/network I/O and no environment-based grant.

This is a trusted-process boundary, not protection against an OS administrator.
Legacy settings retain their behavior; v3 explicitly freezes or routes writes.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

_channel = ContextVar("chronos_write_channel", default=None)
CHANNELS = {"API", "COLLECTOR", "MIGRATION"}


def policy():
    from host_config import load
    settings = load()
    return settings["write_policy"] if settings and settings["schema_version"] == 3 else "LEGACY"


def permitted(channel=None):
    active = _channel.get()
    if active == "LEGACY_READ_ONLY":
        return False
    selected = active if channel is None else channel
    mode = policy()
    if mode == "LEGACY":
        return True
    if mode == "FROZEN":
        return selected == "MIGRATION"
    return mode == "API_ONLY" and selected in CHANNELS


@contextmanager
def service_scope(channel):
    if channel not in CHANNELS:
        raise ValueError("Unknown trusted write channel")
    if _channel.get() == "LEGACY_READ_ONLY":
        raise PermissionError("Legacy interface is read-only; use the common API")
    token = _channel.set(channel)
    try:
        yield
    finally:
        _channel.reset(token)


def service_writer(channel):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            with service_scope(channel):
                return function(*args, **kwargs)
        return wrapped
    return decorate


@contextmanager
def legacy_interface():
    token = _channel.set("LEGACY_READ_ONLY") if policy() != "LEGACY" else None
    try:
        yield
    finally:
        if token is not None:
            _channel.reset(token)
