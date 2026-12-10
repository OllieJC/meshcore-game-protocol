"""Cooperative Tic-tac-toe game, delivery tracking and local recovery."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
import json
from math import isfinite
import os
from pathlib import Path
from random import Random
from tempfile import NamedTemporaryFile
from time import monotonic, time

from mcgp.protocol import Frame, Operation, ProtocolError, payload_digest
from mcgp.transport import Datagram, Transport

GAME_ID = 0x0010
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8),
         (0, 4, 8), (2, 4, 6))
MAX_MATCHES = 32
ACK_WAIT = 180
RETRY_WAIT = 360
LAST_AUTO_ATTEMPT = 2
_MAX_SNAPSHOT = 4096
_CLOCK_ORIGIN = time() - monotonic()


def _local_time() -> float:
    """Unix seconds for snapshots, advancing monotonically while this process runs."""
    return _CLOCK_ORIGIN + monotonic()


class TurnConflict(ProtocolError):
    """A different logical action already occupies this turn."""


def actor(turn: int) -> str:
    """Return the role that owns this turn, including initialisation."""
    return "X" if turn == 0 or turn % 2 else "O"


def other(role: str) -> str:
    return "O" if role == "X" else "X"


def outcome(board: str) -> str | None:
    """Return X, O, draw, or None for a game in progress."""
    for a, b, c in LINES:
        if board[a] != "." and board[a] == board[b] == board[c]:
            return board[a]
    return "draw" if "." not in board else None


def _apply(board: str, frame: Frame) -> str:
    if frame.turn == 0:
        if frame.body:
            raise ProtocolError("initialisation body must be empty")
        return board
    if frame.turn > 9 or outcome(board) is not None:
        raise ProtocolError("game over or turn too large")
    if len(frame.body) != 1 or frame.body[0] > 8:
        raise ProtocolError("invalid cell encoding")
    cell = frame.body[0]
    if board[cell] != ".":
        raise ProtocolError("cell already occupied")
    return board[:cell] + actor(frame.turn) + board[cell + 1:]


def _check_turn_digest(frame: Frame, history: Sequence[Frame]) -> None:
    if frame.ack_digest is None:
        return
    if frame.turn < 2 or frame.ack_digest != payload_digest(history[frame.turn - 1].body):
        raise ProtocolError("reply TURN digest does not match the preceding move")


@dataclass(frozen=True)
class Pending:
    """Highest reserved attempt for a local action awaiting confirmation."""

    turn: int
    attempt: int = 0
    exhausted: bool = False


@dataclass(frozen=True)
class _State:
    history: tuple[Frame, ...] = ()
    board: str = "........."
    replies: tuple[int, ...] = ()
    pending: Pending | None = None
    retry_at: float | None = None
    ack_at: float | None = None


class Match:
    """One prearranged match. Serialise calls and use one writer per state file."""

    def __init__(self, match_id: int, role: str, *, x_key: bytes | None = None,
                 o_key: bytes | None = None, require_signatures: bool = False,
                 signer: Callable[[bytes], bytes] | None = None, channel: str = "local",
                 path: Path | None = None, rng: Random | None = None,
                 clock: Callable[[], float] = _local_time, send_ack_digest: bool = False) -> None:
        Frame(GAME_ID, match_id, 0)
        if role not in ("X", "O", "S"):
            raise ProtocolError("invalid match role")
        if not isinstance(channel, str) or not 1 <= len(channel) <= 128:
            raise ProtocolError("invalid channel binding")
        keys = {"X": x_key, "O": o_key}
        for key in keys.values():
            if key is not None and (not isinstance(key, bytes) or len(key) != 32 or not any(key)):
                raise ProtocolError("invalid MeshCore public key")
        if x_key is not None and x_key == o_key:
            raise ProtocolError("players must have distinct MeshCore public keys")
        if type(require_signatures) is not bool:
            raise ProtocolError("invalid signature policy")
        if require_signatures and (x_key is None or o_key is None or (role != "S" and signer is None)):
            raise ProtocolError("signed play requires both contact keys and a signer for each player")
        if signer is not None and (not callable(signer) or keys.get(role) is None):
            raise ProtocolError("signing requires a local player role and its public key")
        self._keys = {}
        if any(keys.values()):
            try:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            except ImportError as exc:
                raise ProtocolError("install the signing extra to use MeshCore public keys") from exc
            self._keys = {role: Ed25519PublicKey.from_public_bytes(key)
                          for role, key in keys.items() if key is not None}
        if type(send_ack_digest) is not bool:
            raise ProtocolError("invalid ACK digest option")
        self._send_ack_digest = send_ack_digest
        self._require_signatures = require_signatures
        self._signer = signer
        self.match_id = match_id
        self.role = role
        self.channel = channel
        self._path = path
        self._clock = clock
        self._rng = rng
        self._state = self._load() if path is not None else _State()

    @property
    def history(self) -> tuple[Frame, ...]:
        return self._state.history

    @property
    def board(self) -> str:
        return self._state.board

    @property
    def result(self) -> str | None:
        return outcome(self.board)

    @property
    def next_turn(self) -> int:
        return len(self.history)

    @property
    def pending(self) -> Pending | None:
        return self._state.pending

    @property
    def can_play(self) -> bool:
        return self.role == actor(self.next_turn) and self.pending is None and self.result is None

    def render(self) -> str:
        return "\n".join(" | ".join(self.board[i:i + 3]) for i in (0, 3, 6))

    def play(self, cell: int | None = None, *, now: float | None = None, ack_requested: bool = True) -> Frame:
        """Commit a local action and return attempt zero for submission."""
        if not self.can_play:
            raise ProtocolError("local action unavailable")
        if self.next_turn == 0:
            if cell is not None:
                raise ProtocolError("initialise without a cell")
            body = b""
        else:
            if type(cell) is not int or not 0 <= cell <= 8:
                raise ProtocolError("invalid cell")
            body = bytes([cell])
        digest = None
        if self._send_ack_digest and self.next_turn >= 2:
            digest = payload_digest(self.history[-1].body)
        frame = Frame(GAME_ID, self.match_id, self.next_turn, body,
                      ack_requested=ack_requested, ack_digest=digest)
        board = _apply(self.board, frame)
        frame = self._sign(frame)
        replies = self._state.replies
        if self._state.ack_at is not None:
            # This move confirms the last received TURN, including after a restart.
            replies = replies[:-1] + (replies[-1] | (1 << self.history[-1].attempt),)
        if now is None:
            now = self._clock()
        pending = Pending(frame.turn) if ack_requested else None
        retry_at = self._retry_time(now) if pending else None
        self._commit(_State(self.history + (frame,), board, replies + (0,), pending, retry_at))
        return frame

    def _retry_time(self, now: float) -> float:
        jitter = self._rng.uniform(0, 5) if self._rng is not None else 0
        return now + RETRY_WAIT + jitter

    def retry_due(self, now: float) -> Frame | None:
        """Reserve one due retry, or mark the action unconfirmed after its last window."""
        pending = self.pending
        deadline = self._state.retry_at
        if pending is None or deadline is None or now < deadline:
            return None
        if pending.attempt >= LAST_AUTO_ATTEMPT:
            self._commit(replace(self._state, pending=replace(pending, exhausted=True), retry_at=None))
            return None
        pending = replace(pending, attempt=pending.attempt + 1)
        retry = self.history[pending.turn].retry(pending.attempt, self._signer)
        self._verify(retry, self.role)
        deadline = now + RETRY_WAIT if pending.attempt == LAST_AUTO_ATTEMPT else self._retry_time(now)
        self._commit(replace(self._state, pending=pending, retry_at=deadline))
        return retry

    def ack_due(self, now: float) -> Frame | None:
        """Return one standalone ACK if the local player has yet to reply with a move."""
        if self._state.ack_at is None or now < self._state.ack_at:
            return None
        return self._ack(self._state, self.history[-1])

    def _ack(self, state: _State, frame: Frame) -> Frame:
        reply = self._sign(frame.ack(include_digest=self._send_ack_digest))
        replies = list(state.replies)
        replies[frame.turn] |= 1 << frame.attempt
        if state.ack_at is not None and frame.turn == len(state.history) - 1:
            replies[frame.turn] |= 1 << state.history[-1].attempt
            state = replace(state, ack_at=None)
        self._commit(replace(state, replies=tuple(replies)))
        return reply

    def receive(self, frame: Frame, *, sender: str | None = None, now: float | None = None,
                defer_ack: bool = True) -> Frame | None:
        """Accept a TURN and allow three minutes to play. Use defer_ack=False to ACK now."""
        if (frame.game_id, frame.match_id) != (GAME_ID, self.match_id):
            return None
        expected = actor(frame.turn)
        if frame.operation == Operation.ACK:
            if frame.body:
                raise ProtocolError("Tic-tac-toe ACK must have an empty body")
            pending = self.pending
            if (pending is not None and frame.turn == pending.turn and frame.attempt <= pending.attempt
                    and sender in (None, other(expected))):
                self._verify(frame, other(expected))
                if frame.ack_digest is not None and frame.ack_digest != payload_digest(self.history[frame.turn].body):
                    raise ProtocolError("ACK digest does not match the pending turn")
                self._commit(replace(self._state, pending=None, retry_at=None))
            return None

        if sender is not None and sender != expected:
            raise ProtocolError("unexpected sender")
        state = self._state
        if frame.turn > self.next_turn:
            raise ProtocolError("missing prior turn")
        self._verify(frame, expected)
        _check_turn_digest(frame, self.history)
        new_turn = frame.turn == self.next_turn
        if not new_turn:
            accepted = self.history[frame.turn]
            if (accepted.body, accepted.ack_requested, accepted.ack_digest, bool(accepted.signature)) != (
                    frame.body, frame.ack_requested, frame.ack_digest, bool(frame.signature)):
                raise TurnConflict("conflicting committed action")
        else:
            if self.role == expected:
                raise ProtocolError("unexpected action for local player slot")
            pending = self.pending
            if (pending is not None and frame.turn == pending.turn + 1
                    and expected != actor(pending.turn)):
                pending = None
            state = _State(self.history + (frame,), _apply(self.board, frame),
                           state.replies + (0,), pending)

        if (frame.ack_requested and self.role == other(expected)
                and not state.replies[frame.turn] & (1 << frame.attempt)):
            last = state.history[-1]
            waiting = (state.ack_at is not None and frame.turn == last.turn
                       and frame.attempt == last.attempt)
            if defer_ack and new_turn and frame.turn > 0 and outcome(state.board) is None:
                if now is None:
                    now = self._clock()
                state = replace(state, ack_at=now + ACK_WAIT)
            elif not (defer_ack and waiting):
                return self._ack(state, frame)
        if state is not self._state:
            self._commit(state)
        return None

    def due(self, now: float | None = None) -> Frame | None:
        """Service this match on its local clock or a supplied test clock."""
        if now is None:
            now = self._clock()
        return self.ack_due(now) or self.retry_due(now)

    def _sign(self, frame: Frame) -> Frame:
        if self._signer is None:
            return frame
        signed = frame.sign(self._signer)
        self._verify(signed, self.role)
        return signed

    def _verify(self, frame: Frame, role: str) -> None:
        if not frame.signature:
            if self._require_signatures:
                raise ProtocolError("signature required")
            return
        key = self._keys.get(role)
        if key is None:
            raise ProtocolError("missing public key for signature verification")
        from cryptography.exceptions import InvalidSignature

        try:
            key.verify(frame.signature, frame.signing_bytes())
        except InvalidSignature as exc:
            raise ProtocolError("signature verification failed") from exc

    def _identity(self) -> dict:
        return {
            "keys": {role: key.public_bytes_raw().hex() for role, key in self._keys.items()},
            "require_signatures": self._require_signatures,
        }

    def _load(self) -> _State:
        assert self._path is not None
        try:
            with self._path.open("rb") as stream:
                raw = stream.read(_MAX_SNAPSHOT + 1)
        except FileNotFoundError:
            return _State()
        if len(raw) > _MAX_SNAPSHOT:
            raise ProtocolError("match state file too large")
        try:
            obj = json.loads(raw)
            context = (obj["channel"], obj["match_id"], obj["role"])
            if (type(obj["schema"]) is not int or type(obj["match_id"]) is not int
                    or obj["schema"] not in (3, 4) or context != (self.channel, self.match_id, self.role)
                    or obj["identity"] != self._identity()):
                raise ProtocolError("match state belongs to a different context or schema")
            history = obj["history"]
            replies = obj["replies"]
            if not isinstance(history, list) or not isinstance(replies, list) or len(history) != len(replies):
                raise ProtocolError("invalid match history")
            if len(history) > 10:
                raise ProtocolError("too many stored turns")
            frames = []
            board = "........."
            for turn, (encoded, reply) in enumerate(zip(history, replies)):
                frame = Frame.decode(bytes.fromhex(encoded))
                if (frame.game_id, frame.match_id, frame.turn, frame.operation) != (
                        GAME_ID, self.match_id, turn, Operation.TURN):
                    raise ProtocolError("invalid stored turn")
                if actor(turn) == self.role and frame.attempt != 0:
                    raise ProtocolError("invalid stored local attempt")
                if (type(reply) is not int or not 0 <= reply <= 0xF
                        or (reply and not (frame.ack_requested and self.role == other(actor(turn))))):
                    raise ProtocolError("invalid stored ACK")
                self._verify(frame, actor(turn))
                _check_turn_digest(frame, frames)
                board = _apply(board, frame)
                frames.append(frame)
            pending = None
            if obj["pending"] is not None:
                turn, attempt, exhausted = obj["pending"]
                if (not frames or type(turn) is not int or turn != len(frames) - 1
                        or actor(turn) != self.role or not frames[-1].ack_requested
                        or type(attempt) is not int or not 0 <= attempt <= 3
                        or type(exhausted) is not bool or (exhausted and attempt < LAST_AUTO_ATTEMPT)):
                    raise ProtocolError("invalid stored pending turn")
                if frames[-1].signature and self._signer is None and attempt < LAST_AUTO_ATTEMPT:
                    raise ProtocolError("resuming signed retries requires the local signer")
                pending = Pending(turn, attempt, exhausted)
            retry_at = ack_at = None
            can_defer = bool(len(frames) > 1 and self.role == other(actor(frames[-1].turn))
                             and frames[-1].ack_requested and outcome(board) is None
                             and not replies[-1] & (1 << frames[-1].attempt))
            if obj["schema"] == 3:
                now = self._clock()
                if pending and not pending.exhausted:
                    retry_at = now + RETRY_WAIT
                if can_defer:
                    ack_at = now + ACK_WAIT
            else:
                retry_at, ack_at = obj["retry_at"], obj["ack_at"]
                for deadline in (retry_at, ack_at):
                    if deadline is not None and (type(deadline) not in (float, int) or not isfinite(deadline)):
                        raise ProtocolError("invalid stored deadline")
                if ((ack_at is not None) != can_defer
                        or (retry_at is not None) != bool(pending and not pending.exhausted)):
                    raise ProtocolError("timer belongs to the wrong turn")
            return _State(tuple(frames), board, tuple(replies), pending, retry_at, ack_at)
        except ProtocolError:
            raise
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError) as exc:
            raise ProtocolError("invalid match state file") from exc

    def _commit(self, state: _State) -> None:
        if self._path is not None:
            pending = state.pending
            obj = {
                "schema": 4, "channel": self.channel, "match_id": self.match_id, "role": self.role,
                "identity": self._identity(),
                "retry_at": state.retry_at, "ack_at": state.ack_at,
                "history": [frame.encode().hex() for frame in state.history],
                "replies": state.replies,
                "pending": [pending.turn, pending.attempt, pending.exhausted] if pending else None,
            }
            temporary = None
            try:
                with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._path.parent,
                                        prefix=".mcgp-", delete=False) as stream:
                    temporary = Path(stream.name)
                    json.dump(obj, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self._path)
                temporary = None
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        self._state = state


class Client:
    """Route datagrams to a bounded set of explicitly configured matches."""

    def __init__(self, transport: Transport) -> None:
        self.transport = transport
        self._matches: dict[tuple[str, int], Match] = {}

    def add(self, match: Match) -> None:
        key = (match.channel, match.match_id)
        if key in self._matches or len(self._matches) >= MAX_MATCHES:
            raise ProtocolError("duplicate match or configured match limit reached")
        self._matches[key] = match

    def receive(self, datagram: Datagram, *, now: float | None = None, defer_ack: bool = True) -> str:
        """Process a datagram and return 'processed', 'ignored' or 'conflict'."""
        try:
            frame = Frame.decode(datagram.payload)
            match = self._matches.get((datagram.channel, frame.match_id))
            if frame.game_id != GAME_ID or match is None:
                return "ignored"
            pending = match.pending
            reply = match.receive(frame, sender=datagram.sender, now=now, defer_ack=defer_ack)
            if frame.operation == Operation.ACK and (pending is None or match.pending is not None):
                return "ignored"
        except TurnConflict:
            return "conflict"
        except ProtocolError:
            return "ignored"
        if reply is not None:
            self.transport.send(match.channel, reply.encode())
        return "processed"

    def play(self, match: Match, cell: int | None = None, *, now: float | None = None,
             ack_requested: bool = True) -> None:
        if self._matches.get((match.channel, match.match_id)) is not match:
            raise ProtocolError("match is not configured")
        frame = match.play(cell, now=now, ack_requested=ack_requested)
        self.transport.send(match.channel, frame.encode())

    def poll(self, now: float | None = None) -> None:
        """Service automatic acknowledgements and retries on the same clock as play and receive."""
        for match in self._matches.values():
            frame = match.due(now)
            if frame is not None:
                self.transport.send(match.channel, frame.encode())
