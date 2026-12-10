"""Transport-independent codec for MCGP wire version zero."""

from collections.abc import Collection
from dataclasses import dataclass, replace
from enum import IntEnum
import secrets
import struct

WIRE_VERSION = 0
HEADER_SIZE = 10
MAX_FRAME = 165
MAX_BODY = MAX_FRAME - HEADER_SIZE
MAX_TURN = 0xFFFFFF
MAX_MATCH_ID = 0xFFFFFFFF


class ProtocolError(ValueError):
    """A malformed frame or an invalid game action."""


class Operation(IntEnum):
    TURN = 0
    ACK = 1


def new_match_id(existing: Collection[int] = ()) -> int:
    """Draw a uniform non-zero ID outside the known IDs in this game/channel."""
    while True:
        candidate = secrets.randbelow(MAX_MATCH_ID) + 1
        if candidate not in existing:
            return candidate


@dataclass(frozen=True)
class Frame:
    """A validated common header and an opaque game-specific body."""

    game_id: int
    match_id: int
    turn: int
    body: bytes = b""
    operation: Operation = Operation.TURN
    ack_requested: bool = False
    attempt: int = 0

    def __post_init__(self) -> None:
        if type(self.game_id) is not int or not 0x0010 <= self.game_id <= 0xFFFE:
            raise ProtocolError("reserved or invalid game ID")
        if type(self.match_id) is not int or not 1 <= self.match_id <= MAX_MATCH_ID:
            raise ProtocolError("invalid match ID")
        if type(self.turn) is not int or not 0 <= self.turn <= MAX_TURN:
            raise ProtocolError("invalid turn number")
        if type(self.attempt) is not int or not 0 <= self.attempt <= 3:
            raise ProtocolError("invalid attempt")
        if not isinstance(self.operation, Operation):
            raise ProtocolError("unsupported operation")
        if type(self.ack_requested) is not bool:
            raise ProtocolError("invalid ACK request flag")
        if not isinstance(self.body, bytes) or len(self.body) > MAX_BODY:
            raise ProtocolError("invalid body")
        if self.operation == Operation.ACK and self.ack_requested:
            raise ProtocolError("ACK cannot request an ACK")
        if self.operation == Operation.TURN and self.attempt and not self.ack_requested:
            raise ProtocolError("a TURN retry requires an ACK request")

    def encode(self) -> bytes:
        """Encode the complete MCGP datagram without transport framing."""
        flags = (WIRE_VERSION << 6) | (int(self.operation) << 3) | (self.ack_requested << 2)
        header = struct.pack("<BHI", flags | self.attempt, self.game_id, self.match_id)
        return header + self.turn.to_bytes(3, "little") + self.body

    @classmethod
    def decode(cls, raw: bytes) -> "Frame":
        """Decode common fields. The game must validate the body and context."""
        if not isinstance(raw, bytes) or not HEADER_SIZE <= len(raw) <= MAX_FRAME:
            raise ProtocolError("invalid frame length or type")
        flags, game_id, match_id = struct.unpack_from("<BHI", raw)
        if flags >> 6 != WIRE_VERSION:
            raise ProtocolError("unsupported version")
        try:
            operation = Operation((flags >> 3) & 7)
        except ValueError as exc:
            raise ProtocolError("reserved operation") from exc
        return cls(game_id, match_id, int.from_bytes(raw[7:10], "little"), raw[10:],
                   operation, bool(flags & 4), flags & 3)

    def retry(self) -> "Frame":
        """Return the next attempt of an ACK-requested TURN."""
        if self.operation != Operation.TURN or not self.ack_requested or self.attempt == 3:
            raise ProtocolError("retry not available")
        return replace(self, attempt=self.attempt + 1)

    def ack(self, body: bytes = b"") -> "Frame":
        """Build an ACK. Call only after game-level acceptance."""
        if self.operation != Operation.TURN or not self.ack_requested:
            raise ProtocolError("ACK not requested")
        return Frame(self.game_id, self.match_id, self.turn, body, Operation.ACK,
                     attempt=self.attempt)
