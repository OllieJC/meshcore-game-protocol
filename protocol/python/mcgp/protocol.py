"""Transport-independent codec for MCGP wire version zero."""

from binascii import crc32
from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace
from enum import IntEnum
import secrets
import struct

WIRE_VERSION = 0
SIGNED = 0x20
ACK_DIGEST = 0x10
RECIPIENT = 0x04
ACK_DIGEST_SIZE = 4
SENDER_SIZE = 4
HEADER_SIZE = 12
SIGNATURE_SIZE = 64
MIN_FRAME = HEADER_SIZE
MAX_FRAME = 165
MAX_BODY = MAX_FRAME - HEADER_SIZE
MAX_SIGNED_BODY = MAX_BODY - SIGNATURE_SIZE
MAX_TURN = 0xFFFF
MAX_MATCH_ID = 0xFFFF


class ProtocolError(ValueError):
    """A malformed frame or an invalid game action."""


class Operation(IntEnum):
    TURN = 0
    ACK = 1


def new_match_id(existing: Collection[int] = ()) -> int:
    """Draw a uniform non-zero ID unused by this sender in this game and channel."""
    # Avoid an unbounded search if a large part of the sender's ID space is occupied.
    used = {n for n in existing if 1 <= n <= MAX_MATCH_ID}
    if len(used) == MAX_MATCH_ID:
        raise ProtocolError("match ID space exhausted")
    if len(used) > MAX_MATCH_ID // 2:
        return secrets.choice([n for n in range(1, MAX_MATCH_ID + 1) if n not in used])
    while True:
        candidate = secrets.randbelow(MAX_MATCH_ID) + 1
        if candidate not in used:
            return candidate


def sender_prefix(public_key: bytes) -> bytes:
    """Return the first four bytes of a raw 32-byte MeshCore public key."""
    if not isinstance(public_key, bytes) or len(public_key) != 32:
        raise ProtocolError("expected a 32-byte MeshCore public key")
    return public_key[:SENDER_SIZE]


def payload_digest(body: bytes) -> int:
    """Return CRC-32/ISO-HDLC of the acknowledged TURN's game body."""
    if not isinstance(body, bytes):
        raise ProtocolError("expected game body bytes")
    return crc32(body)


@dataclass(frozen=True)
class Frame:
    """A common header, opaque game body, optional ACK digest and optional Ed25519 signature."""

    sender: bytes = field(kw_only=True)
    game_id: int
    match_id: int
    turn: int
    body: bytes = b""
    operation: Operation = Operation.TURN
    recipient: bytes | None = field(default=None, kw_only=True)
    attempt: int = 0
    signature: bytes = b""
    ack_digest: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.sender, bytes) or len(self.sender) != SENDER_SIZE:
            raise ProtocolError("sender must be four raw public-key bytes")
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
        if self.recipient is not None and (not isinstance(self.recipient, bytes) or len(self.recipient) != 4):
            raise ProtocolError("recipient must be four raw public-key bytes")
        if not isinstance(self.body, bytes) or len(self.body) > MAX_BODY:
            raise ProtocolError("invalid body")
        if not isinstance(self.signature, bytes) or len(self.signature) not in (0, SIGNATURE_SIZE):
            raise ProtocolError("invalid signature length")
        if self.ack_digest is not None:
            if type(self.ack_digest) is not int or not 0 <= self.ack_digest <= 0xFFFFFFFF:
                raise ProtocolError("invalid ACK digest")
            if self.operation == Operation.TURN and self.turn == 0:
                raise ProtocolError("initial TURN cannot acknowledge a previous TURN")
        digest_size = ACK_DIGEST_SIZE if self.ack_digest is not None else 0
        if len(self.body) + len(self.signature) + digest_size + self.header_size > MAX_FRAME:
            raise ProtocolError("body and trailers too large")

    @property
    def header_size(self) -> int:
        return HEADER_SIZE + (4 if self.recipient is not None else 0)

    def _message(self, signed: bool) -> bytes:
        flags = (WIRE_VERSION << 13) | (SIGNED if signed else 0) | (int(self.operation) << 3)
        flags |= (RECIPIENT if self.recipient is not None else 0) | self.attempt
        digest = b""
        if self.ack_digest is not None:
            flags |= ACK_DIGEST
            digest = self.ack_digest.to_bytes(ACK_DIGEST_SIZE, "little")
        header = struct.pack("<H", flags) + self.sender + (self.recipient or b"")
        return header + struct.pack("<HHH", self.game_id, self.match_id, self.turn) + self.body + digest

    def signing_bytes(self) -> bytes:
        """All bytes preceding the signature, starting with the header with SIGNED set."""
        digest_size = ACK_DIGEST_SIZE if self.ack_digest is not None else 0
        if self.header_size + len(self.body) + digest_size + SIGNATURE_SIZE > MAX_FRAME:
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
        flags = int.from_bytes(raw[:2], "little")
        header_end = HEADER_SIZE + (4 if flags & RECIPIENT else 0)
        if flags >> 13 != WIRE_VERSION:
            raise ProtocolError("unsupported version")
        if flags & 0x1FC0:
            raise ProtocolError("reserved flags must be zero")
        signature_at = len(raw) - (SIGNATURE_SIZE if flags & SIGNED else 0)
        body_end = signature_at - (ACK_DIGEST_SIZE if flags & ACK_DIGEST else 0)
        if body_end < header_end:
            raise ProtocolError("truncated header or trailer")
        operation = Operation((flags >> 3) & 1)
        digest = int.from_bytes(raw[body_end:signature_at], "little") if flags & ACK_DIGEST else None
        recipient = raw[6:10] if flags & RECIPIENT else None
        game_id, match_id, turn = struct.unpack_from("<HHH", raw, header_end - 6)
        return cls(game_id, match_id, turn,
                   raw[header_end:body_end], operation, flags & 3, raw[signature_at:], digest,
                   sender=raw[2:6], recipient=recipient)

    def retry(self, attempt: int, signer: Callable[[bytes], bytes] | None = None) -> "Frame":
        """Prepare a later attempt of this action, signing the updated header if needed."""
        if (self.operation != Operation.TURN
                or type(attempt) is not int or not self.attempt < attempt <= 3):
            raise ProtocolError("retry not available")
        retry = replace(self, attempt=attempt, signature=b"")
        if self.signature:
            if signer is None:
                raise ProtocolError("signed retry requires a signer")
            return retry.sign(signer)
        return retry

    def ack(self, body: bytes = b"", *, sender: bytes, include_digest: bool = False) -> "Frame":
        """Prepare a separate ACK after accepting a TURN."""
        if self.operation != Operation.TURN:
            raise ProtocolError("only a TURN can be acknowledged")
        if self.recipient is not None and self.recipient != sender:
            raise ProtocolError("TURN addressed to a different recipient")
        if type(include_digest) is not bool:
            raise ProtocolError("invalid ACK digest option")
        digest = payload_digest(self.body) if include_digest else None
        return Frame(self.game_id, self.match_id, self.turn, body, Operation.ACK,
                     sender=sender, recipient=self.sender if self.recipient is not None else None,
                     attempt=self.attempt, ack_digest=digest)
