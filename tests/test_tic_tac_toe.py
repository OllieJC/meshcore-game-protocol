from dataclasses import replace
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

from wire_fixtures import PRIVATE_KEYS, PUBLIC_KEYS, make_match, seal, turn as signed_turn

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
        self.x, self.o, self.s = (make_match(MID, role, rng=Random(0)) for role in ("X", "O", "S"))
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
        self.assertNotEqual(turn.signature, retry.signature)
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
            self.x.receive(signed_turn(GAME_ID, MID, 2, b"\x04"), sender="O")
        with self.assertRaises(ProtocolError):
            self.x.receive(signed_turn(GAME_ID, MID, 2, b"\x00"), sender="S")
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
        for alternate in (signed_turn(GAME_ID, MID, 1, b"\x03", ack_requested=True),
                          signed_turn(GAME_ID, MID, 1, b"\x04")):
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

    def test_forged_turn_cannot_change_state_or_trigger_ack(self):
        move = self.x.play(4, now=0)
        wrong_signer = seal(move, "O")
        for invalid in (wrong_signer, replace(move, attempt=1), replace(move, body=b"\x03"),
                        replace(move, ack_requested=False)):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ProtocolError, "signature"):
                self.o.receive(invalid)
        self.assertEqual(self.o.next_turn, 1)
        self.assertIsNotNone(self.o.receive(move))

    def test_ack_signature_authenticates_its_own_header_and_expected_role(self):
        action = self.x.play(4, now=0)
        ack = self.o.receive(action)
        self.x.retry_due(60)
        for invalid in (replace(ack, attempt=1), seal(ack, "X")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ProtocolError, "signature"):
                self.x.receive(invalid)
        self.assertEqual(self.x.pending, Pending(1, 1))
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)

    def test_reordered_attempts_each_get_one_ack(self):
        action = self.x.play(4, now=0)
        retry = action.retry(3, PRIVATE_KEYS["X"].sign)
        self.assertEqual(self.o.receive(retry).attempt, 3)
        self.assertEqual(self.o.receive(action).attempt, 0)
        self.assertIsNone(self.o.receive(action))
        self.assertEqual(self.o.history[-1], retry)

    def test_lost_deferred_reply_retry_answers_without_reapplying(self):
        action = self.x.play(4, now=0)
        self.assertIsNone(self.o.receive(action, defer_ack=True))
        self.o.play(0, now=0)  # The reply TURN is lost.
        retry = self.x.retry_due(60)
        ack = self.o.receive(retry, defer_ack=True)
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)
        self.assertIsNone(self.o.receive(retry, defer_ack=True))
        self.assertEqual(self.o.next_turn, 3)
        self.x.receive(self.o.retry_due(60))
        self.assertEqual(self.x.board, self.o.board)

    def test_required_and_unknown_signatures(self):
        strict_x = make_match(MID, "X", require_signatures=True)
        strict_o = make_match(MID, "O", require_signatures=True)
        init = strict_x.play(now=0)
        with self.assertRaisesRegex(ProtocolError, "signature required"):
            strict_o.receive(replace(init, signature=b""))
        self.assertEqual(strict_o.next_turn, 0)
        with self.assertRaisesRegex(ProtocolError, "missing public key"):
            Match(MID, "O").receive(init)
        ack = strict_o.receive(init, defer_ack=True)
        with self.assertRaisesRegex(ProtocolError, "signature required"):
            strict_x.receive(replace(ack, signature=b""))
        strict_x.receive(ack)
        move = strict_x.play(4, now=1)
        self.assertIsNone(strict_o.receive(move, defer_ack=True))
        reply = strict_o.play(0, now=2)
        with self.assertRaisesRegex(ProtocolError, "signature required"):
            strict_x.receive(replace(reply, signature=b""))
        self.assertEqual(strict_x.pending, Pending(1))
        strict_x.receive(reply)
        self.assertIsNone(strict_x.pending)
        for role in ("X", "O", "S"):
            with self.assertRaises(ProtocolError):
                Match(MID, role, require_signatures=True)

    def test_optional_signatures_keep_duplicate_trust_and_check_signer(self):
        move = self.x.play(4, now=0)
        self.o.receive(move, defer_ack=True)
        with self.assertRaises(TurnConflict):
            self.o.receive(replace(move, signature=b""))
        self.assertEqual(self.o.history[-1], move)
        for key in (b"", bytes(32), b"x" * 31):
            with self.assertRaises(ProtocolError):
                Match(MID, "S", x_key=key)
        with self.assertRaises(ProtocolError):
            Match(MID, "S", x_key=PUBLIC_KEYS["X"], o_key=PUBLIC_KEYS["X"])
        with self.assertRaises(ProtocolError):
            Match(MID, "S", signer=PRIVATE_KEYS["X"].sign)

    def test_unrequested_ack_is_never_sent_or_tracked(self):
        x, o = make_match(MID, "X"), make_match(MID, "O")
        self.assertIsNone(o.receive(x.play(now=0, ack_requested=False)))
        self.assertTrue(x.can_play)
        self.assertIsNone(o.receive(x.play(4, now=0, ack_requested=False)))
        self.assertEqual(x.board, o.board)
        self.assertIsNone(x.pending)
        self.assertIsNone(x.retry_due(1000))

    def test_turn_zero_gate_and_local_actor(self):
        x, o = make_match(MID, "X"), make_match(MID, "O")
        init = x.play(now=0)
        with self.assertRaises(ProtocolError):
            x.play(0, now=1)
        with self.assertRaises(ProtocolError):
            o.receive(signed_turn(GAME_ID, MID, 0, b"x"))
        with self.assertRaises(ProtocolError):
            o.receive(signed_turn(GAME_ID, MID, 1, b"\x01"), sender="X")
        x.receive(o.receive(init))
        o.receive(x.play(0, now=1))
        with self.assertRaises(ProtocolError):
            o.receive(signed_turn(GAME_ID, MID, 2, b"\x01"))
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
        client, match = Client(transport), make_match(MID, "S")
        client.add(match)
        for vector in GAME_VECTORS["spectator_trace"]:
            self.assertEqual(client.receive(Datagram("local", bytes.fromhex(vector["frame_hex"]))),
                             vector["status"])
            self.assertEqual((match.board, match.next_turn), (vector["board"], vector["next_turn"]))
        self.assertEqual(transport.sent, [])
        with self.assertRaises(ProtocolError):
            client.play(match, 7, now=0)


class NetworkTests(unittest.TestCase):
    def test_five_packet_reply_sequence_matches_interoperability_vectors(self):
        # X plays without signing. O signs using the key already known to X and S.
        peers = {}
        for role in ("X", "O", "S"):
            match = Match(MID, role, o_key=PUBLIC_KEYS["O"],
                          signer=PRIVATE_KEYS["O"].sign if role == "O" else None)
            client = Client(Capture())
            client.add(match)
            peers[role] = client, match
        x, xm = peers["X"]
        o, om = peers["O"]
        spectator, sm = peers["S"]
        x.play(xm, now=0)
        channel, data = x.transport.sent.pop()
        o.receive(Datagram(channel, data))
        spectator.receive(Datagram(channel, data))
        x.receive(Datagram(*o.transport.sent.pop()))

        for row in GAME_VECTORS["reply_sequence"]:
            source, match = peers[row["sender"]]
            receiver, remote = peers["O" if row["sender"] == "X" else "X"]
            packet = bytes.fromhex(row["frame_hex"])
            frame = Frame.decode(packet)
            if frame.operation == Operation.TURN:
                source.play(match, frame.body[0], now=frame.turn, ack_requested=frame.ack_requested)
            self.assertEqual(source.transport.sent, [("local", packet)])
            datagram = Datagram(*source.transport.sent.pop())  # No simulated sender metadata.
            pending = remote.pending
            self.assertEqual(receiver.receive(datagram, defer_ack=frame.turn in (1, 2)), "processed")
            spectator.receive(datagram)
            if row["effect"] in ("TURN+ACK", "ACK"):
                self.assertEqual(pending.turn, frame.turn - (frame.operation == Operation.TURN))
                self.assertIsNone(remote.pending)
            else:
                self.assertIsNone(pending)
        self.assertTrue(all(not c.transport.sent for c, _ in peers.values()))
        self.assertEqual((xm.board, om.board, sm.board), ("OO.XX....",) * 3)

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
        a, b, c = make_match(1, "S", channel="a"), make_match(2, "S", channel="a"), make_match(1, "S", channel="b")
        for match in (a, b, c):
            client.add(match)
        for channel, game_id, match_id in (("c", GAME_ID, 1), ("a", GAME_ID, 3),
                                           ("a", 0x0011, 1), ("a", 0x001A, 1),
                                           ("a", 0xFF00, 1)):
            self.assertEqual(client.receive(Datagram(channel, signed_turn(game_id, match_id, 0).encode())),
                             "ignored")
        self.assertEqual(client.receive(Datagram("a", b"truncated")), "ignored")
        for channel, match_id, expected in (("a", 1, (1, 0, 0)), ("b", 1, (1, 0, 1)),
                                            ("a", 2, (1, 1, 1))):
            client.receive(Datagram(channel, signed_turn(GAME_ID, match_id, 0).encode()))
            self.assertEqual(tuple(match.next_turn for match in (a, b, c)), expected)
        with self.assertRaises(ProtocolError):
            client.add(make_match(1, "X", channel="a"))
        for match_id in range(3, MAX_MATCHES):
            client.add(make_match(match_id, "S", channel="a"))
        with self.assertRaises(ProtocolError):
            client.add(make_match(MAX_MATCHES, "S", channel="a"))


class PersistenceTests(unittest.TestCase):
    def test_recovery_preserves_pending_attempts_duplicate_acks_and_terminal_board(self):
        with TemporaryDirectory() as directory:
            paths = {role: Path(directory) / role for role in ("X", "O")}
            x, o = (make_match(MID, role, path=paths[role], rng=Random(0)) for role in paths)
            x.receive(o.receive(x.play(now=0)))
            turn = x.play(4, now=0)
            o.receive(turn)  # ACK is lost.
            o = make_match(MID, "O", path=paths["O"])
            self.assertIsNone(o.receive(turn))
            retry = x.retry_due(60)
            late_ack = o.receive(retry)
            x = make_match(MID, "X", path=paths["X"], rng=Random(0))
            self.assertEqual(x.pending, Pending(1, 1))
            self.assertIsNone(x.retry_due(100))
            self.assertIsNone(x.retry_due(159))
            self.assertEqual(x.retry_due(220).attempt, 2)
            self.assertEqual(x.retry_due(460).attempt, 3)
            x.retry_due(940)
            x = make_match(MID, "X", path=paths["X"])
            self.assertEqual(x.pending, Pending(1, 3, True))
            x.receive(late_ack)
            self.assertIsNone(make_match(MID, "X", path=paths["X"]).pending)
            for player, peer, cell in ((o, x, 0), (x, o, 3), (o, x, 1), (x, o, 5)):
                player.receive(peer.receive(player.play(cell, now=1000)))
            self.assertEqual(make_match(MID, "X", path=paths["X"]).result, "X")
            self.assertEqual(make_match(MID, "O", path=paths["O"]).board, x.board)

    def test_state_write_failure_keeps_previous_state_and_sends_no_ack(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = make_match(MID, "O", path=path)
            transport = Capture()
            client = Client(transport)
            client.add(match)
            init = Datagram("local", signed_turn(GAME_ID, MID, 0, ack_requested=True).encode())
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
            match = make_match(MID, "X", path=path)
            transport = Capture()
            client = Client(transport)
            client.add(match)
            with patch.object(transport, "send", side_effect=TransportError("queue full")):
                with self.assertRaises(TransportError):
                    client.play(match, now=0)
                with self.assertRaises(TransportError):
                    client.poll(60)
            recovered = make_match(MID, "X", path=path)
            self.assertEqual(recovered.pending, Pending(0, 1))
            self.assertEqual(recovered.next_turn, 1)

    def test_corrupted_or_wrong_context_state_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = make_match(MID, "X", channel="a", path=path)
            match.play(now=0)
            for match_id, role, channel in ((MID + 1, "X", "a"), (MID, "O", "a"), (MID, "X", "b")):
                with self.assertRaises(ProtocolError):
                    make_match(match_id, role, channel=channel, path=path)
            with self.assertRaises(ProtocolError):
                make_match(MID, "X", channel="a", path=path, require_signatures=True)
            state = json.loads(path.read_text())
            frame = state["history"][0]
            state["history"][0] = frame[:-2] + ("00" if frame[-2:] != "00" else "01")
            path.write_text(json.dumps(state))
            with self.assertRaisesRegex(ProtocolError, "signature"):
                make_match(MID, "X", channel="a", path=path)
            for raw in ("x" * 4097, "{broken", "[]", "null", "[" * 4000):
                path.write_text(raw)
                with self.assertRaises(ProtocolError):
                    make_match(MID, "X", channel="a", path=path)
