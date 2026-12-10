"""Cooperative Tic-tac-toe game, delivery tracking and local recovery."""

from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from random import Random, SystemRandom
from tempfile import NamedTemporaryFile

from .protocol import Frame, Operation, ProtocolError
from .transport import Datagram, Transport

GAME_ID = 0x0010
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8),
         (0, 4, 8), (2, 4, 6))
MAX_MATCHES = 32
_MAX_SNAPSHOT = 4096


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


class Match:
    """One prearranged match. Serialise calls and use one writer per state file."""

    def __init__(self, match_id: int, role: str, *, channel: str = "local",
                 path: Path | None = None, rng: Random | None = None) -> None:
        Frame(GAME_ID, match_id, 0)
        if role not in ("X", "O", "S"):
            raise ProtocolError("invalid match role")
        if not isinstance(channel, str) or not 1 <= len(channel) <= 128:
            raise ProtocolError("invalid channel binding")
        self.match_id = match_id
        self.role = role
        self.channel = channel
        self._path = path
        self._rng = rng if rng is not None else SystemRandom()
        self._deadline: float | None = None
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

    def play(self, cell: int | None = None, *, now: float, ack_requested: bool = True) -> Frame:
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
        frame = Frame(GAME_ID, self.match_id, self.next_turn, body, ack_requested=ack_requested)
        state = _State(self.history + (frame,), _apply(self.board, frame),
                       self._state.replies + (-1,), Pending(frame.turn) if ack_requested else None)
        self._commit(state)
        if self.pending is not None:
            self._arm(now, 0)
        return frame

    def _arm(self, now: float, attempt: int) -> None:
        self._deadline = now + self._rng.uniform(30, 60) * 2 ** attempt

    def retry_due(self, now: float) -> Frame | None:
        """Reserve a due attempt once, or mark delivery unconfirmed after the final wait."""
        pending = self.pending
        if pending is None or pending.exhausted:
            return None
        if self._deadline is None:
            self._arm(now, pending.attempt)
            return None
        if now < self._deadline:
            return None
        if pending.attempt == 3:
            self._commit(replace(self._state, pending=replace(pending, exhausted=True)))
            return None
        pending = replace(pending, attempt=pending.attempt + 1)
        self._commit(replace(self._state, pending=pending))
        self._arm(now, pending.attempt)
        return replace(self.history[pending.turn], attempt=pending.attempt)

    def receive(self, frame: Frame, *, sender: str | None = None) -> Frame | None:
        """Validate a received frame and return any game-level ACK to submit."""
        if (frame.game_id, frame.match_id) != (GAME_ID, self.match_id):
            return None
        expected = actor(frame.turn)
        if frame.operation == Operation.ACK:
            if frame.body:
                raise ProtocolError("Tic-tac-toe ACK must have an empty body")
            pending = self.pending
            if (pending is not None and frame.turn == pending.turn and frame.attempt <= pending.attempt
                    and sender in (None, other(expected))):
                self._commit(replace(self._state, pending=None))
            return None

        if sender is not None and sender != expected:
            raise ProtocolError("unexpected sender")
        state = self._state
        if frame.turn > self.next_turn:
            raise ProtocolError("missing prior turn")
        if frame.turn < self.next_turn:
            accepted = self.history[frame.turn]
            if (accepted.body, accepted.ack_requested) != (frame.body, frame.ack_requested):
                raise TurnConflict("conflicting committed action")
        else:
            if self.role == expected:
                raise ProtocolError("unexpected action for local player slot")
            pending = self.pending
            if (pending is not None and frame.turn == pending.turn + 1
                    and expected != actor(pending.turn)):
                pending = None
            state = _State(self.history + (frame,), _apply(self.board, frame),
                           state.replies + (-1,), pending)

        reply = None
        if (frame.ack_requested and self.role == other(expected)
                and frame.attempt > state.replies[frame.turn]):
            replies = list(state.replies)
            replies[frame.turn] = frame.attempt
            state = replace(state, replies=tuple(replies))
            reply = frame.ack()
        if state is not self._state:
            self._commit(state)
        return reply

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
            context = (obj["schema"], obj["channel"], obj["match_id"], obj["role"])
            if (type(obj["schema"]) is not int or type(obj["match_id"]) is not int
                    or context != (1, self.channel, self.match_id, self.role)):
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
                if type(reply) is not int or (reply != -1 and not (
                        frame.ack_requested and self.role == other(actor(turn))
                        and frame.attempt <= reply <= 3)):
                    raise ProtocolError("invalid stored ACK")
                board = _apply(board, frame)
                frames.append(frame)
            pending = None
            if obj["pending"] is not None:
                turn, attempt, exhausted = obj["pending"]
                if (not frames or type(turn) is not int or turn != len(frames) - 1
                        or actor(turn) != self.role or not frames[-1].ack_requested
                        or type(attempt) is not int or not 0 <= attempt <= 3
                        or type(exhausted) is not bool or (exhausted and attempt != 3)):
                    raise ProtocolError("invalid stored pending turn")
                pending = Pending(turn, attempt, exhausted)
            return _State(tuple(frames), board, tuple(replies), pending)
        except ProtocolError:
            raise
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise ProtocolError("invalid match state file") from exc

    def _commit(self, state: _State) -> None:
        if self._path is not None:
            pending = state.pending
            obj = {
                "schema": 1, "channel": self.channel, "match_id": self.match_id, "role": self.role,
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
        if state.pending is None:
            self._deadline = None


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

    def receive(self, datagram: Datagram) -> str:
        """Process a datagram and return 'processed', 'ignored' or 'conflict'."""
        try:
            frame = Frame.decode(datagram.payload)
            match = self._matches.get((datagram.channel, frame.match_id))
            if frame.game_id != GAME_ID or match is None:
                return "ignored"
            reply = match.receive(frame, sender=datagram.sender)
        except TurnConflict:
            return "conflict"
        except ProtocolError:
            return "ignored"
        if reply is not None:
            self.transport.send(match.channel, reply.encode())
        return "processed"

    def play(self, match: Match, cell: int | None = None, *, now: float,
             ack_requested: bool = True) -> None:
        if self._matches.get((match.channel, match.match_id)) is not match:
            raise ProtocolError("match is not configured")
        frame = match.play(cell, now=now, ack_requested=ack_requested)
        self.transport.send(match.channel, frame.encode())

    def poll(self, now: float) -> None:
        """Service due retries in the configured matches."""
        for match in self._matches.values():
            frame = match.retry_due(now)
            if frame is not None:
                self.transport.send(match.channel, frame.encode())
