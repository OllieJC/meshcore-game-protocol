"""Transport-independent codec for MCGP wire version zero."""

from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from enum import IntEnum
import secrets
import struct

WIRE_VERSION = 0
SIGNED = 0x20
HEADER_SIZE = 10
SIGNATURE_SIZE = 64
MIN_FRAME = HEADER_SIZE
MAX_FRAME = 165
MAX_BODY = MAX_FRAME - HEADER_SIZE
MAX_SIGNED_BODY = MAX_BODY - SIGNATURE_SIZE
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
    """A common header, opaque game body and optional Ed25519 signature."""

    game_id: int
    match_id: int
    turn: int
    body: bytes = b""
    operation: Operation = Operation.TURN
    ack_requested: bool = False
    attempt: int = 0
    signature: bytes = b""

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
        if not isinstance(self.signature, bytes) or len(self.signature) not in (0, SIGNATURE_SIZE):
            raise ProtocolError("invalid signature length")
        if self.signature and len(self.body) > MAX_SIGNED_BODY:
            raise ProtocolError("signed body too large")
        if self.operation == Operation.ACK and self.ack_requested:
            raise ProtocolError("ACK cannot request an ACK")
        if self.operation == Operation.TURN and self.attempt and not self.ack_requested:
            raise ProtocolError("a TURN retry requires an ACK request")

    def _message(self, signed: bool) -> bytes:
        flags = (WIRE_VERSION << 6) | (SIGNED if signed else 0) | (int(self.operation) << 3)
        flags |= (self.ack_requested << 2) | self.attempt
        header = struct.pack("<BHI", flags, self.game_id, self.match_id)
        return header + self.turn.to_bytes(3, "little") + self.body

    def signing_bytes(self) -> bytes:
        """The transmitted header (SIGNED set) and game body, in wire order."""
        if len(self.body) > MAX_SIGNED_BODY:
            raise ProtocolError("signed body too large")
        return self._message(True)

    def sign(self, signer: Callable[[bytes], bytes]) -> "Frame":
        """Append a signature made by a local key or a companion radio."""
        signature = signer(self.signing_bytes())
        if not isinstance(signature, bytes) or len(signature) != SIGNATURE_SIZE:
            raise ProtocolError("signer must return a 64-byte signature")
        return replace(self, signature=signature)

    def encode(self) -> bytes:
        """Encode the complete MCGP datagram without transport framing."""
        return self._message(bool(self.signature)) + self.signature

    @classmethod
    def decode(cls, raw: bytes) -> "Frame":
        """Decode fields. The receiver must verify the signature and game context."""
        if not isinstance(raw, bytes) or not MIN_FRAME <= len(raw) <= MAX_FRAME:
            raise ProtocolError("invalid frame length or type")
        flags, game_id, match_id = struct.unpack_from("<BHI", raw)
        if flags >> 6 != WIRE_VERSION:
            raise ProtocolError("unsupported version")
        signed = bool(flags & SIGNED)
        if signed and len(raw) < HEADER_SIZE + SIGNATURE_SIZE:
            raise ProtocolError("truncated signed frame")
        try:
            operation = Operation((flags >> 3) & 3)
        except ValueError as exc:
            raise ProtocolError("reserved operation") from exc
        end = len(raw) - SIGNATURE_SIZE if signed else len(raw)
        return cls(game_id, match_id, int.from_bytes(raw[7:10], "little"),
                   raw[HEADER_SIZE:end], operation, bool(flags & 4), flags & 3, raw[end:])

    def retry(self, attempt: int, signer: Callable[[bytes], bytes] | None = None) -> "Frame":
        """Prepare a later attempt of this action, signing the updated header if needed."""
        if (self.operation != Operation.TURN or not self.ack_requested
                or type(attempt) is not int or not self.attempt < attempt <= 3):
            raise ProtocolError("retry not available")
        retry = replace(self, attempt=attempt, signature=b"")
        if self.signature:
            if signer is None:
                raise ProtocolError("signed retry requires a signer")
            return retry.sign(signer)
        return retry

    def ack(self, body: bytes = b"") -> "Frame":
        """Prepare a separate ACK after accepting a TURN."""
        if self.operation != Operation.TURN or not self.ack_requested:
            raise ProtocolError("ACK not requested")
        return Frame(self.game_id, self.match_id, self.turn, body, Operation.ACK,
                     attempt=self.attempt)
