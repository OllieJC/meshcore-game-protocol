"""Datagram interface shared by host applications and transport adapters."""

from dataclasses import dataclass
from typing import Protocol


class TransportError(OSError):
    """A local submission failed or its outcome is unknown."""


@dataclass(frozen=True)
class Datagram:
    """Received bytes on a stable local channel binding.

    Sender metadata is available only from transports that can supply it.
    """

    channel: str
    payload: bytes
    sender: str | None = None


class Transport(Protocol):
    def send(self, channel: str, payload: bytes) -> None:
        """Submit a datagram locally or raise TransportError."""
