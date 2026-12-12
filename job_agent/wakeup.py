"""Tell waiting listeners that an assisted application was queued.

A Redis pub/sub channel carries only the hint "something was queued". The
database stays the source of truth: a listener that gets the hint, or none
within its timeout, checks the database. A missed hint therefore delays a job
but never loses it. Anything that must wait for a queued job (the observer's
claim request now, a server-sent events stream later) listens with
``subscribe()``.
"""
from contextlib import contextmanager
from functools import lru_cache

import redis
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

CHANNEL = "job_agent:assisted_queued"


@lru_cache(maxsize=1)
def _connection_for(url):
    return redis.Redis.from_url(url)


def _client():
    if not settings.REDIS_URL:
        raise ImproperlyConfigured("REDIS_URL must be set to wake the assisted apply observer.")
    return _connection_for(settings.REDIS_URL)


def publish_queued():
    """Wake every listener. Call after the queued application is committed."""
    _client().publish(CHANNEL, "queued")


class Listener:
    def __init__(self, pubsub):
        self._pubsub = pubsub

    def wait(self, timeout: float) -> bool:
        """Block up to ``timeout`` seconds. True if a hint arrived, False if not."""
        message = self._pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout)
        return message is not None


@contextmanager
def subscribe():
    """Start listening. Subscribe before checking the database, so a hint sent
    between the check and the wait is not missed."""
    pubsub = _client().pubsub()
    pubsub.subscribe(CHANNEL)
    try:
        yield Listener(pubsub)
    finally:
        pubsub.close()
