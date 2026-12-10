import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.tic_tac_toe import setup
from mcgp.protocol import Frame, Operation, ProtocolError
from mcgp.simulation import Network
from mcgp.tic_tac_toe import Client, GAME_ID, MAX_MATCHES, Match, Pending, TurnConflict, actor
from mcgp.transport import Datagram, TransportError

MID = 0x12345678
GAME_VECTORS = json.loads(
    (Path(__file__).resolve().parents[1] / "games/tic-tac-toe/test-vectors.json").read_text()
)


class Capture:
    def __init__(self):
        self.sent = []

    def send(self, channel, payload):
        self.sent.append((channel, payload))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.x, self.o, self.s = (Match(MID, role, rng=Random(0)) for role in ("X", "O", "S"))
        initial = self.x.play(now=0)
        ack = self.o.receive(initial, sender="X")
        self.s.receive(initial, sender="X")
        self.x.receive(ack, sender="O")

    def test_lost_ack_retry_is_idempotent_and_delayed_ack_confirms(self):
        turn = self.x.play(4, now=0)
        first_ack = self.o.receive(turn, sender="X")
        self.assertIsNone(self.o.receive(turn, sender="X"))
        self.assertIsNone(self.x.retry_due(29))
        retry = self.x.retry_due(60)
        self.assertEqual(self.o.receive(retry, sender="X").attempt, 1)
        self.assertIsNone(self.o.receive(retry, sender="X"))
        self.assertIsNone(self.o.receive(turn, sender="X"))
        self.assertEqual(self.o.history[-1], turn)
        self.assertEqual(self.o.board.count("X"), 1)
        self.x.receive(first_ack, sender="O")
        self.x.receive(first_ack, sender="O")
        self.assertIsNone(self.x.pending)
        self.assertIsNone(self.x.retry_due(1000))

    def test_invalid_next_move_cannot_implicitly_confirm(self):
        self.o.receive(self.x.play(4, now=0), sender="X")
        with self.assertRaises(ProtocolError):
            self.x.receive(Frame(GAME_ID, MID, 2, b"\x04"), sender="O")
        with self.assertRaises(ProtocolError):
            self.x.receive(Frame(GAME_ID, MID, 2, b"\x00"), sender="S")
        self.assertEqual(self.x.pending, Pending(1))
        self.x.receive(self.o.play(0, now=1), sender="O")
        self.assertIsNone(self.x.pending)
        self.assertEqual(self.x.board, self.o.board)

    def test_conflict_and_illegal_actions_do_not_change_state(self):
        with self.assertRaises(ProtocolError):
            self.o.play(0, now=0)
        for cell in (None, -1, 9, True):
            with self.assertRaises(ProtocolError):
                self.x.play(cell, now=0)
        turn = self.x.play(4, now=0)
        self.o.receive(turn)
        for alternate in (Frame(GAME_ID, MID, 1, b"\x03", ack_requested=True),
                          Frame(GAME_ID, MID, 1, b"\x04")):
            with self.assertRaises(TurnConflict):
                self.o.receive(alternate)
        with self.assertRaises(ProtocolError):
            self.o.play(4, now=0)
        self.assertEqual(self.o.history[-1], turn)
        self.assertEqual(self.o.next_turn, 2)

    def test_ack_filtering_and_expected_participant(self):
        turn = self.x.play(4, now=0)
        ack = self.o.receive(turn, sender="X")
        self.x.receive(Frame(GAME_ID, MID + 1, 1, operation=Operation.ACK))
        self.x.receive(Frame(GAME_ID, MID, 0, operation=Operation.ACK))
        self.x.receive(Frame(GAME_ID, MID, 3, operation=Operation.ACK))
        self.x.receive(Frame(GAME_ID, MID, 1, operation=Operation.ACK, attempt=1))
        self.x.receive(ack, sender="S")
        self.x.receive(ack, sender="X")
        with self.assertRaises(ProtocolError):
            self.x.receive(turn.ack(b"\x00"))
        self.assertEqual(self.x.pending, Pending(1))
        self.x.receive(ack, sender="O")
        self.assertIsNone(self.x.pending)

    def test_unrequested_ack_is_never_sent_or_tracked(self):
        x, o = Match(MID, "X"), Match(MID, "O")
        self.assertIsNone(o.receive(x.play(now=0, ack_requested=False)))
        self.assertTrue(x.can_play)
        self.assertIsNone(o.receive(x.play(4, now=0, ack_requested=False)))
        self.assertEqual(x.board, o.board)
        self.assertIsNone(x.pending)
        self.assertIsNone(x.retry_due(1000))

    def test_turn_zero_gate_and_local_actor(self):
        x, o = Match(MID, "X"), Match(MID, "O")
        init = x.play(now=0)
        with self.assertRaises(ProtocolError):
            x.play(0, now=1)
        with self.assertRaises(ProtocolError):
            o.receive(Frame(GAME_ID, MID, 0, b"x"))
        with self.assertRaises(ProtocolError):
            o.receive(Frame(GAME_ID, MID, 1, b"\x01"), sender="X")
        x.receive(o.receive(init))
        o.receive(x.play(0, now=1))
        with self.assertRaises(ProtocolError):
            o.receive(Frame(GAME_ID, MID, 2, b"\x01"))
        self.assertEqual(o.next_turn, 2)

    def test_retry_exhaustion_can_be_resolved_after_acceptance(self):
        turn = self.x.play(4, now=0)
        ack = self.o.receive(turn)
        for attempt, due in enumerate((60, 180, 420), start=1):
            self.assertEqual(self.x.retry_due(due).attempt, attempt)
            self.assertIsNone(self.x.retry_due(due))
        self.assertIsNone(self.x.retry_due(900))
        self.assertEqual(self.x.pending, Pending(1, 3, True))
        self.assertEqual(self.x.board, self.o.board)
        self.assertIsNone(self.x.retry_due(10000))
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)

    def test_match_vectors_complete_with_spectator(self):
        for vector in GAME_VECTORS["matches"]:
            with self.subTest(vector["name"]):
                network = Network()
                peers = setup(network, MID)
                client, match = peers["X"]
                client.play(match, now=network.now)
                network.advance()
                for turn, cell in enumerate(vector["cells"], 1):
                    client, match = peers[actor(turn)]
                    client.play(match, cell, now=network.now)
                    network.advance()
                for _, match in peers.values():
                    self.assertEqual((match.board, match.result), (vector["board"], vector["result"]))
                    self.assertIsNone(match.pending)
                    with self.assertRaises(ProtocolError):
                        match.play(2, now=0)
                spectator = peers["S"][1]
                with self.assertRaises(ProtocolError):
                    spectator.receive(Frame(GAME_ID, MID, spectator.next_turn, b"\x08"))

    def test_spectator_interoperability_trace(self):
        transport = Capture()
        client, match = Client(transport), Match(MID, "S")
        client.add(match)
        for vector in GAME_VECTORS["spectator_trace"]:
            self.assertEqual(client.receive(Datagram("local", bytes.fromhex(vector["frame_hex"]))),
                             vector["status"])
            self.assertEqual((match.board, match.next_turn), (vector["board"], vector["next_turn"]))
        self.assertEqual(transport.sent, [])
        with self.assertRaises(ProtocolError):
            client.play(match, 7, now=0)


class NetworkTests(unittest.TestCase):
    def test_loss_duplication_and_reordering_with_actual_datagrams(self):
        emitted = []

        def impair(datagram, receiver):
            emitted.append(datagram)
            frame = Frame.decode(datagram.payload)
            if frame.operation == Operation.TURN and frame.turn == 0 and frame.attempt == 0:
                return (5,) if receiver == "S" else ()
            if frame.operation == Operation.TURN and frame.turn == 0:
                return (0, 1)
            if frame.operation == Operation.ACK and frame.turn == 1:
                return ()  # Receiver commits, but ACK is never delivered.
            if frame.operation == Operation.TURN and frame.turn == 1 and receiver == "S":
                return (5,)  # O's response overtakes turn 1 at the spectator.
            return (0,)

        network = Network(impair)
        peers = setup(network, MID)
        x, xm = peers["X"]
        o, om = peers["O"]
        _, sm = peers["S"]
        x.play(xm, now=0)
        network.advance(60)
        self.assertEqual((om.next_turn, sm.next_turn), (0, 1))
        x.poll(network.now)
        network.advance()
        self.assertIsNone(xm.pending)
        x.play(xm, 4, now=network.now)
        network.advance()
        self.assertEqual(xm.pending, Pending(1))
        self.assertEqual(om.board, xm.board)
        o.play(om, 0, now=network.now)
        network.advance(5)
        self.assertIsNone(xm.pending)
        self.assertEqual((sm.next_turn, om.next_turn), (2, 3))
        self.assertEqual(om.pending, None)
        self.assertEqual(xm.board, om.board)
        # The spectator fills the gap using a previously captured TURN.
        self.assertEqual(peers["S"][0].receive(Datagram("local", om.history[2].encode(), "O")),
                         "processed")
        self.assertEqual(sm.board, xm.board)
        self.assertNotIn("S", {datagram.sender for datagram in emitted})

    def test_concurrent_matches_channel_and_game_isolation(self):
        client = Client(Capture())
        a, b, c = Match(1, "S", channel="a"), Match(2, "S", channel="a"), Match(1, "S", channel="b")
        for match in (a, b, c):
            client.add(match)
        for channel, game_id, match_id in (("c", GAME_ID, 1), ("a", GAME_ID, 3),
                                           ("a", 0x0011, 1), ("a", 0x001A, 1),
                                           ("a", 0xFF00, 1)):
            self.assertEqual(client.receive(Datagram(channel, Frame(game_id, match_id, 0).encode())),
                             "ignored")
        self.assertEqual(client.receive(Datagram("a", b"truncated")), "ignored")
        for channel, match_id, expected in (("a", 1, (1, 0, 0)), ("b", 1, (1, 0, 1)),
                                            ("a", 2, (1, 1, 1))):
            client.receive(Datagram(channel, Frame(GAME_ID, match_id, 0).encode()))
            self.assertEqual(tuple(match.next_turn for match in (a, b, c)), expected)
        with self.assertRaises(ProtocolError):
            client.add(Match(1, "X", channel="a"))
        for match_id in range(3, MAX_MATCHES):
            client.add(Match(match_id, "S", channel="a"))
        with self.assertRaises(ProtocolError):
            client.add(Match(MAX_MATCHES, "S", channel="a"))


class PersistenceTests(unittest.TestCase):
    def test_recovery_preserves_pending_attempts_duplicate_acks_and_terminal_board(self):
        with TemporaryDirectory() as directory:
            paths = {role: Path(directory) / role for role in ("X", "O")}
            x, o = (Match(MID, role, path=paths[role], rng=Random(0)) for role in paths)
            x.receive(o.receive(x.play(now=0)))
            turn = x.play(4, now=0)
            o.receive(turn)  # ACK is lost.
            o = Match(MID, "O", path=paths["O"])
            self.assertIsNone(o.receive(turn))
            retry = x.retry_due(60)
            late_ack = o.receive(retry)
            x = Match(MID, "X", path=paths["X"], rng=Random(0))
            self.assertEqual(x.pending, Pending(1, 1))
            self.assertIsNone(x.retry_due(100))
            self.assertIsNone(x.retry_due(159))
            self.assertEqual(x.retry_due(220).attempt, 2)
            self.assertEqual(x.retry_due(460).attempt, 3)
            x.retry_due(940)
            x = Match(MID, "X", path=paths["X"])
            self.assertEqual(x.pending, Pending(1, 3, True))
            x.receive(late_ack)
            self.assertIsNone(Match(MID, "X", path=paths["X"]).pending)
            for player, peer, cell in ((o, x, 0), (x, o, 3), (o, x, 1), (x, o, 5)):
                player.receive(peer.receive(player.play(cell, now=1000)))
            self.assertEqual(Match(MID, "X", path=paths["X"]).result, "X")
            self.assertEqual(Match(MID, "O", path=paths["O"]).board, x.board)

    def test_state_write_failure_keeps_previous_state_and_sends_no_ack(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = Match(MID, "O", path=path)
            transport = Capture()
            client = Client(transport)
            client.add(match)
            init = Datagram("local", Frame(GAME_ID, MID, 0, ack_requested=True).encode())
            with patch("mcgp.tic_tac_toe.os.replace", side_effect=OSError("disk issue")):
                with self.assertRaises(OSError):
                    client.receive(init)
            self.assertEqual(match.next_turn, 0)
            self.assertEqual(list(path.parent.iterdir()), [])
            self.assertEqual(transport.sent, [])
            client.receive(init)
            self.assertEqual(len(transport.sent), 1)

    def test_send_failure_does_not_lose_a_reserved_attempt(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = Match(MID, "X", path=path)
            transport = Capture()
            client = Client(transport)
            client.add(match)
            with patch.object(transport, "send", side_effect=TransportError("queue full")):
                with self.assertRaises(TransportError):
                    client.play(match, now=0)
                with self.assertRaises(TransportError):
                    client.poll(60)
            recovered = Match(MID, "X", path=path)
            self.assertEqual(recovered.pending, Pending(0, 1))
            self.assertEqual(recovered.next_turn, 1)

    def test_corrupted_or_wrong_context_state_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = Match(MID, "X", channel="a", path=path)
            match.play(now=0)
            for match_id, role, channel in ((MID + 1, "X", "a"), (MID, "O", "a"), (MID, "X", "b")):
                with self.assertRaises(ProtocolError):
                    Match(match_id, role, channel=channel, path=path)
            for raw in ("x" * 4097, "{broken", "[]", "null", "[" * 4000):
                path.write_text(raw)
                with self.assertRaises(ProtocolError):
                    Match(MID, "X", channel="a", path=path)
