"""UTC timestamps stored as ISO-8601 text with a Z suffix."""

from datetime import datetime, timezone

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def utc_now():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.astimezone(timezone.utc).strftime(ISO_FORMAT)


def parse(text):
    return datetime.strptime(text, ISO_FORMAT).replace(tzinfo=timezone.utc)
