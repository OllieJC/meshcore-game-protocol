from dataclasses import replace
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mcgp_tictactoe.demo import setup
from mcgp.protocol import Frame, Operation, ProtocolError
from mcgp.simulation import Network
from mcgp_tictactoe.match import Client, GAME_ID, MAX_MATCHES, open_invitation, Match, Pending, TurnConflict, actor
from mcgp.transport import Datagram, TransportError

from game_fixtures import PRIVATE_KEYS, PUBLIC_KEYS, make_match, seal, turn as signed_turn

MID = 0x5678
GAME_VECTORS = json.loads(
    (Path(__file__).resolve().parents[2] / "test-vectors.json").read_text()
)


class Capture:
    def __init__(self):
        self.sent = []

    def send(self, channel, payload):
        self.sent.append((channel, payload))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.x, self.o, self.s = (make_match(MID, role) for role in ("X", "O", "S"))
        initial = self.x.play(now=0)
        ack = self.o.receive(initial, sender="X")
        self.s.receive(initial, sender="X")
        self.x.receive(ack, sender="O")

    def test_lost_ack_retry_is_idempotent_and_delayed_ack_confirms(self):
        turn = self.x.play(4, now=0)
        first_ack = self.o.receive(turn, sender="X", defer_ack=False)
        self.assertIsNone(self.o.receive(turn, sender="X"))
        self.assertIsNone(self.x.retry_due(29))
        retry = self.x.retry_due(360)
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

    def test_reply_must_carry_responders_prefix(self):
        move = self.x.play(4, now=0)
        self.o.receive(move, now=0)
        ack = self.o.ack_due(180)
        reply = self.o.play(0)
        self.assertEqual(move.sender, PUBLIC_KEYS["X"][:4])
        for frame in (ack, reply):
            self.assertEqual(frame.sender, PUBLIC_KEYS["O"][:4])
            wrong = replace(frame, sender=move.sender, signature=b"")
            for invalid in (wrong, seal(wrong, "O"), seal(frame, "X")):
                with self.subTest(operation=frame.operation), self.assertRaises(ProtocolError):
                    self.x.receive(invalid)
                self.assertEqual((self.x.next_turn, self.x.pending), (2, Pending(1)))
        self.x.receive(reply)
        self.assertIsNone(self.x.pending)

    def test_matching_prefixes_need_full_key_verification(self):
        x_key = PUBLIC_KEYS["X"]
        # Invert the encoded Edwards point's sign bit. The two keys share a prefix.
        o_key = x_key[:-1] + bytes([x_key[-1] ^ 0x80])
        watch = Match(MID, "S", x_key=x_key, o_key=o_key)
        setup = seal(replace(self.x.history[0], recipient=x_key[:4]), "X")
        with self.assertRaisesRegex(ProtocolError, "ambiguous"):
            watch.receive(replace(setup, signature=b""))
        self.assertIsNone(watch.receive(setup))
        self.assertIsNone(watch.receive(seal(replace(self.x.play(4), recipient=x_key[:4]), "X")))
        false_reply = seal(Frame(GAME_ID, MID, 2, b"\x00", sender=x_key[:4], recipient=x_key[:4]), "X")
        with self.assertRaisesRegex(ProtocolError, "signature"):
            watch.receive(false_reply)
        self.assertEqual(watch.board, "....X....")

    def test_digest_on_explicit_and_implicit_replies(self):
        # X and the spectator verify digests even when their own send preference is off.
        o = make_match(MID, "O", send_ack_digest=True)
        self.assertEqual(o.receive(self.x.history[0]).ack_digest, 0)
        move = self.x.play(4, now=0)
        with self.assertRaises(ProtocolError):
            o.receive(seal(replace(move, ack_digest=0), "X"))
        self.s.receive(move)
        o.receive(move, now=0)
        ack = o.ack_due(180)
        self.assertEqual((ack.turn, ack.ack_digest), (1, 0xD56F2B94))
        reply = o.play(0)
        self.assertEqual((reply.turn, reply.body.hex(), reply.ack_digest), (2, "00", 0xD56F2B94))
        for bad in (seal(replace(ack, ack_digest=0), "O"),
                    seal(replace(reply, ack_digest=0), "O")):
            with self.assertRaises(ProtocolError):
                self.x.receive(bad)
            self.assertEqual((self.x.next_turn, self.x.pending), (2, Pending(1)))
        with self.assertRaises(ProtocolError):
            self.s.receive(seal(replace(reply, ack_digest=0), "O"))
        self.assertIsNone(self.s.receive(reply))
        self.assertIsNone(self.x.receive(reply))
        self.assertEqual((self.x.board, self.x.pending), (self.s.board, None))
        self.assertIsNone(self.x.receive(ack))  # Delayed standalone ACK.
        with self.assertRaises(TurnConflict):
            self.s.receive(seal(replace(reply, ack_digest=None), "O"))

    def test_digest_persists_across_retry_and_recovery(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "o.json"
            o = make_match(MID, "O", path=path, send_ack_digest=True)
            o.receive(self.x.history[0])
            o.receive(self.x.play(4, now=0))
            reply = o.play(0, now=0)
            restored = make_match(MID, "O", path=path)
            retry = restored.retry_due(360)
            self.assertEqual((retry.ack_digest, retry.attempt), (0xD56F2B94, 1))
            self.assertNotEqual(retry.signature, reply.signature)
            self.x.receive(retry)
            obj = json.loads(path.read_bytes())
            obj["history"][-1] = seal(replace(reply, ack_digest=0), "O").encode().hex()
            path.write_text(json.dumps(obj))
            with self.assertRaises(ProtocolError):
                make_match(MID, "O", path=path)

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
        for alternate in (signed_turn(GAME_ID, MID, 1, b"\x03"),
                          replace(turn, signature=b"")):
            with self.assertRaises(TurnConflict):
                self.o.receive(alternate)
        with self.assertRaises(ProtocolError):
            self.o.play(4, now=0)
        self.assertEqual(self.o.history[-1], turn)
        self.assertEqual(self.o.next_turn, 2)

    def test_ack_filtering_and_expected_participant(self):
        turn = self.x.play(4, now=0)
        ack = self.o.receive(turn, sender="X", defer_ack=False)
        self.x.receive(Frame(GAME_ID, MID + 1, 1, operation=Operation.ACK, sender=PUBLIC_KEYS["O"][:4]))
        self.x.receive(Frame(GAME_ID, MID, 0, operation=Operation.ACK, sender=PUBLIC_KEYS["O"][:4]))
        self.x.receive(Frame(GAME_ID, MID, 3, operation=Operation.ACK, sender=PUBLIC_KEYS["O"][:4]))
        self.x.receive(Frame(GAME_ID, MID, 1, operation=Operation.ACK, attempt=1, sender=PUBLIC_KEYS["O"][:4]))
        self.x.receive(ack, sender="S")
        self.x.receive(ack, sender="X")
        with self.assertRaises(ProtocolError):
            self.x.receive(turn.ack(b"\x00", sender=PUBLIC_KEYS["O"][:4]))
        self.assertEqual(self.x.pending, Pending(1))
        self.x.receive(ack, sender="O")
        self.assertIsNone(self.x.pending)

    def test_forged_turn_cannot_change_state_or_trigger_ack(self):
        move = self.x.play(4, now=0)
        wrong_signer = seal(move, "O")
        for invalid in (wrong_signer, replace(move, attempt=1), replace(move, body=b"\x03"),
                        replace(move, ack_digest=None, signature=bytes(64))):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ProtocolError, "signature"):
                self.o.receive(invalid)
        self.assertEqual(self.o.next_turn, 1)
        self.assertIsNotNone(self.o.receive(move, defer_ack=False))

    def test_ack_signature_authenticates_its_own_header_and_expected_role(self):
        action = self.x.play(4, now=0)
        ack = self.o.receive(action, defer_ack=False)
        self.x.retry_due(360)
        for invalid in (replace(ack, attempt=1), seal(ack, "X")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ProtocolError, "signature"):
                self.x.receive(invalid)
        self.assertEqual(self.x.pending, Pending(1, 1))
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)

    def test_reordered_attempts_each_get_one_ack(self):
        action = self.x.play(4, now=0)
        retry = action.retry(3, PRIVATE_KEYS["X"].sign)
        self.assertEqual(self.o.receive(retry, defer_ack=False).attempt, 3)
        self.assertEqual(self.o.receive(action, defer_ack=False).attempt, 0)
        self.assertIsNone(self.o.receive(action))
        self.assertEqual(self.o.history[-1], retry)

    def test_lost_deferred_reply_retry_answers_without_reapplying(self):
        action = self.x.play(4, now=0)
        self.assertIsNone(self.o.receive(action, defer_ack=True))
        self.o.play(0, now=0)  # The reply TURN is lost.
        retry = self.x.retry_due(360)
        ack = self.o.receive(retry, defer_ack=True)
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)
        self.assertIsNone(self.o.receive(retry, defer_ack=True))
        self.assertEqual(self.o.next_turn, 3)
        self.x.receive(self.o.retry_due(360))
        self.assertEqual(self.x.board, self.o.board)

    def test_required_and_unknown_signatures(self):
        strict_x = make_match(MID, "X", require_signatures=True)
        strict_o = make_match(MID, "O", require_signatures=True)
        init = strict_x.play(now=0)
        with self.assertRaisesRegex(ProtocolError, "signature required"):
            strict_o.receive(replace(init, signature=b""))
        self.assertEqual(strict_o.next_turn, 0)
        with self.assertRaisesRegex(ProtocolError, "public key"):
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

    def test_receipt_of_final_move_when_first_ack_is_lost(self):
        x, o, spectator = (make_match(MID, role) for role in ("X", "O", "S"))
        for player, peer, cell in ((x, o, None), (x, o, 0), (o, x, 3),
                                   (x, o, 1), (o, x, 4), (x, o, 2)):
            move = player.play(cell, now=0)
            self.assertIsNone(spectator.receive(move))
            ack = peer.receive(move, now=0)
            if cell is None:
                player.receive(ack)
        self.assertEqual(x.result, "X")
        self.assertEqual(x.pending, Pending(5))
        self.assertIsNotNone(ack)  # Drop the explicit final ACK.
        retry = x.retry_due(360)
        self.assertEqual(retry.recipient, PUBLIC_KEYS[peer.role][:4])
        recovered_ack = o.receive(retry)
        self.assertEqual(recovered_ack.recipient, move.sender)
        self.assertIsNone(o.receive(retry))
        self.assertIsNone(spectator.receive(retry))
        x.receive(recovered_ack)
        self.assertIsNone(x.pending)
        self.assertEqual((o.board, spectator.board, o.next_turn), (x.board, x.board, 6))

    def test_open_invitation_selects_a_sender_before_next_turn(self):
        vectors = GAME_VECTORS["open_match"]
        offer = open_invitation(MID, PUBLIC_KEYS["O"], PRIVATE_KEYS["O"].sign)
        self.assertEqual(offer.encode().hex(), vectors["invitation"])
        x = make_match(MID, "X", send_ack_digest=True)
        watch = make_match(MID, "S")
        for m in (x, watch):
            self.assertIsNone(m.receive(offer))
            self.assertIsNone(m.due(9999))
        move = x.play(4)
        self.assertEqual(move.encode().hex(), vectors["join_turn"])
        watch.receive(move)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "o.json"
            o = make_match(MID, "O", path=path, send_ack_digest=True)
            with self.assertRaises(ProtocolError):
                o.accept_open_reply(offer, replace(move, signature=bytes(64)))
            self.assertFalse(path.exists())
            ack = o.accept_open_reply(offer, move)
            self.assertEqual(ack.encode().hex(), vectors["selection_ack"])
            x.receive(ack)
            with self.assertRaises(ProtocolError):
                o.accept_open_reply(offer, move)
            o = make_match(MID, "O", path=path, send_ack_digest=True)
            second = o.play(0)
            self.assertEqual(second.encode().hex(), vectors["next_turn"])
            watch.receive(second)
            x.receive(second)
            self.assertEqual(watch.board, x.board)

    def test_withdraw_competing_open_join_survives_restart(self):
        offer = open_invitation(MID, PUBLIC_KEYS["O"])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "join.json"
            x = make_match(MID, "X", path=path)
            x.receive(offer)
            x.play(3)
            x.withdraw_join()
            restored = make_match(MID, "X", path=path)
            self.assertFalse(restored.can_play)
            self.assertEqual(restored.board, ".........")
            self.assertIsNone(restored.due(9999))
            self.assertIsNone(restored.pending)

    def test_disjoint_senders_can_reuse_a_match_id(self):
        client = Client(Capture())
        games = []
        for first in (1, 3):
            keys = dict(x_key=bytes([first]) * 32, o_key=bytes([first + 1]) * 32)
            spectator = Match(MID, "S", **keys)
            client.add(spectator)
            games.append((spectator, Match(MID, "X", **keys)))
        first_watch, first_x = games[0]
        second_watch, second_x = games[1]
        self.assertEqual(client.receive(Datagram("local", first_x.play().encode())), "processed")
        self.assertEqual((first_watch.next_turn, second_watch.next_turn), (1, 0))
        self.assertEqual(client.receive(Datagram("local", second_x.play().encode())), "processed")
        self.assertEqual((first_watch.next_turn, second_watch.next_turn), (1, 1))
        # Recipient-less offers from different senders with the same ID also route independently.
        invite_client = Client(Capture())
        for i in (1, 3):
            watch = Match(MID, "S", x_key=bytes([i]) * 32, o_key=bytes([i + 1]) * 32)
            invite_client.add(watch)
            offer = open_invitation(MID, bytes([i + 1]) * 32)
            self.assertEqual(invite_client.receive(Datagram("local", offer.encode())), "processed")
            self.assertEqual(watch.history, (offer,))
        self.assertEqual(invite_client.transport.sent, [])
        with self.assertRaises(ProtocolError):
            client.add(Match(MID, "S", x_key=bytes([4])*32, o_key=bytes([5])*32))
        self.assertEqual(client.transport.sent, [])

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
        ack = self.o.receive(turn, defer_ack=False)
        for attempt, due in enumerate((360, 720), start=1):
            self.assertEqual(self.x.retry_due(due).attempt, attempt)
            self.assertIsNone(self.x.retry_due(due))
        self.assertIsNone(self.x.retry_due(1080))
        self.assertEqual(self.x.pending, Pending(1, 2, True))
        self.assertEqual(self.x.board, self.o.board)
        self.assertIsNone(self.x.retry_due(10000))
        self.x.receive(ack)
        self.assertIsNone(self.x.pending)

    def test_automatic_ack_once_at_three_minutes_even_with_duplicate(self):
        action = self.x.play(4, now=0)
        self.assertIsNone(self.o.receive(action, now=10))
        self.assertIsNone(self.o.receive(action, now=189))
        self.assertIsNone(self.o.due(189))
        ack = self.o.due(190)
        self.assertEqual((ack.operation, ack.turn, ack.attempt), (Operation.ACK, 1, 0))
        self.x.receive(ack)
        self.assertIsNone(self.o.due(999))
        self.assertIsNone(self.o.receive(action, now=1000))
        self.assertIsNone(self.x.due(1000))
        self.assertTrue(self.o.can_play)

    def test_retry_during_ack_window_never_creates_two_automatic_acks(self):
        action = self.x.play(4, now=0)
        self.o.receive(action, now=350)
        retry = self.x.retry_due(360)
        ack = self.o.receive(retry, now=361)
        self.assertEqual((ack.operation, ack.attempt), (Operation.ACK, 1))
        self.assertIsNone(self.o.receive(action, now=370))
        self.assertIsNone(self.o.due(530))

    def test_sender_exhaustion_still_accepts_late_reply_move(self):
        action = self.x.play(4, now=0)
        self.o.receive(action, now=0)
        self.assertIsNone(self.x.due(359))
        retry = self.x.due(360)
        self.assertIsNone(self.x.due(719))
        final = self.x.due(720)
        self.assertNotEqual(retry.signature, final.signature)
        self.assertIsNone(self.x.due(1079))
        self.assertEqual(self.x.pending, Pending(1, 2))
        self.assertIsNone(self.x.due(1080))
        self.assertEqual(self.x.pending, Pending(1, 2, True))
        self.assertIsNone(self.x.due(5000))
        self.x.receive(self.o.play(0, now=5000), now=5000)
        self.assertIsNone(self.x.pending)
        self.assertEqual(self.x.board, self.o.board)

    def test_reply_two_minutes_after_final_send_cancels_both_timers(self):
        self.x.play(4, now=0)  # Initial TURN and first retry never reach O.
        self.x.due(360)
        final = self.x.due(720)
        self.assertEqual(final.attempt, 2)
        self.assertIsNone(self.o.receive(final, now=720))
        reply = self.o.play(0, now=840)
        self.x.receive(reply, now=840)
        self.assertIsNone(self.x.pending)
        self.assertIsNone(self.o.due(900))  # O already answered with a TURN.
        self.assertIsNone(self.x.due(1019))
        ack = self.x.due(1020)
        self.o.receive(ack)
        self.assertIsNone(self.o.pending)
        self.assertIsNone(self.x.due(1080))
        self.assertEqual(self.x.board, self.o.board)

    def test_retry_jitter_never_shortens_six_minute_window(self):
        x = make_match(MID, "X", rng=Random(0))
        x.play(now=0)
        for attempt, start in ((1, 0), (2, 365)):
            self.assertIsNone(x.due(start + 360))
            self.assertEqual(x.due(start + 365).attempt, attempt)
        self.assertIsNone(x.due(1090))
        self.assertEqual(x.pending, Pending(0, 2, True))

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
                    spectator.receive(Frame(GAME_ID, MID, spectator.next_turn, b"\x08", sender=PUBLIC_KEYS["O"][:4]))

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
            match = Match(MID, role, x_key=PUBLIC_KEYS["X"], o_key=PUBLIC_KEYS["O"],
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
                source.play(match, frame.body[0], now=frame.turn, recipient=frame.recipient)
            self.assertEqual(source.transport.sent, [("local", packet)])
            datagram = Datagram(*source.transport.sent.pop())  # No simulated sender metadata.
            pending = remote.pending
            self.assertEqual(receiver.receive(datagram, defer_ack=frame.turn != 3), "processed")
            spectator.receive(datagram)
            if row["effect"] in ("TURN+ACK", "ACK"):
                self.assertEqual(pending.turn, frame.turn - (frame.operation == Operation.TURN))
                self.assertIsNone(remote.pending)
            else:
                self.assertIsNone(pending)
        self.assertTrue(all(not c.transport.sent for c, _ in peers.values()))
        self.assertEqual((xm.board, om.board, sm.board), ("OO.XX....",) * 3)

    def test_signed_turn_retry_at_six_reply_at_eight_auto_ack_at_eleven_minutes(self):
        sent = []

        def deliver(datagram, recipient):
            frame = Frame.decode(datagram.payload)
            if recipient == "S":
                sent.append((network.now, frame))
            if recipient == "O" and frame.turn == 1 and frame.attempt == 0:
                return ()
            return (0,)

        network = Network(deliver)
        peers = setup(network, MID, sign=("X", "O"))
        x, xm = peers["X"]
        o, om = peers["O"]

        def step(seconds):
            network.advance(seconds)
            for client, _ in peers.values():
                client.poll()
            network.advance()

        x.play(xm)
        step(0)
        sent.clear()
        x.play(xm, 4)
        step(359)
        self.assertEqual(om.next_turn, 1)
        step(1)
        self.assertEqual(om.next_turn, 2)
        step(120)
        o.play(om, 0)
        step(0)
        self.assertIsNone(xm.pending)
        step(179)
        self.assertEqual(om.pending, Pending(2))
        step(1)
        self.assertIsNone(om.pending)
        step(600)
        self.assertEqual([(when, f.operation.name, f.turn, f.attempt) for when, f in sent],
                         [(0, "TURN", 1, 0), (360, "TURN", 1, 1), (480, "TURN", 2, 0),
                          (660, "ACK", 2, 0)])
        self.assertTrue(all(len(f.signature) == 64 for _, f in sent))
        self.assertNotEqual(sent[0][1].signature, sent[1][1].signature)
        self.assertTrue(all(match.board == xm.board for _, match in peers.values()))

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
                return (185,)  # O's response overtakes turn 1 at the spectator.
            return (0,)

        network = Network(impair)
        peers = setup(network, MID)
        x, xm = peers["X"]
        o, om = peers["O"]
        _, sm = peers["S"]
        x.play(xm, now=0)
        network.advance(360)
        self.assertEqual((om.next_turn, sm.next_turn), (0, 1))
        x.poll(network.now)
        network.advance()
        self.assertIsNone(xm.pending)
        x.play(xm, 4, now=network.now)
        network.advance()
        self.assertEqual(xm.pending, Pending(1))
        self.assertEqual(om.board, xm.board)
        network.advance(180)
        o.poll(network.now)  # ACK 1 leaves O but is lost.
        network.advance()
        o.play(om, 0, now=network.now)
        network.advance(5)
        self.assertIsNone(xm.pending)
        self.assertEqual((sm.next_turn, om.next_turn), (2, 3))
        self.assertEqual(om.pending, Pending(2))
        network.advance(175)
        x.poll(network.now)
        network.advance()
        self.assertIsNone(om.pending)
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
            x, o = (make_match(MID, role, path=paths[role]) for role in paths)
            x.receive(o.receive(x.play(now=0)))
            turn = x.play(4, now=0)
            o.receive(turn, defer_ack=False)  # ACK is lost.
            o = make_match(MID, "O", path=paths["O"])
            self.assertIsNone(o.receive(turn))
            retry = x.retry_due(360)
            late_ack = o.receive(retry)
            x = make_match(MID, "X", path=paths["X"])
            self.assertEqual(x.pending, Pending(1, 1))
            self.assertIsNone(x.retry_due(400))
            self.assertIsNone(x.retry_due(719))
            self.assertEqual(x.retry_due(720).attempt, 2)
            self.assertIsNone(x.retry_due(1080))
            x = make_match(MID, "X", path=paths["X"])
            self.assertEqual(x.pending, Pending(1, 2, True))
            x.receive(late_ack)
            self.assertIsNone(make_match(MID, "X", path=paths["X"]).pending)
            for player, peer, cell in ((o, x, 0), (x, o, 3), (o, x, 1), (x, o, 5)):
                player.receive(peer.receive(player.play(cell, now=1200), defer_ack=False))
            self.assertEqual(make_match(MID, "X", path=paths["X"]).result, "X")
            self.assertEqual(make_match(MID, "O", path=paths["O"]).board, x.board)

    def test_restart_keeps_original_ack_deadline_and_cancellation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "o"
            x, o = make_match(MID, "X"), make_match(MID, "O", path=path)
            x.receive(o.receive(x.play(now=0)))
            move = x.play(4, now=0)
            o.receive(move, now=10)
            o = make_match(MID, "O", path=path)
            self.assertIsNone(o.due(189))
            self.assertIsNone(o.receive(move, now=189))
            x.receive(o.due(190))
            self.assertIsNone(make_match(MID, "O", path=path).due(191))
            reply = o.play(0, now=195)
            x.receive(reply, now=195)
            o.receive(x.play(3, now=210), now=210)
            o = make_match(MID, "O", path=path)
            o.play(1, now=230)
            self.assertIsNone(make_match(MID, "O", path=path).due(500))

    def test_earlier_header_snapshots_are_rejected_without_rewriting(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "match.json"
            setup = make_match(MID, "X", path=path).play()
            snapshot = json.loads(path.read_bytes())
            self.assertEqual(snapshot["schema"], 6)
            self.assertEqual(make_match(MID, "X", path=path).history[0], setup)
            signed_bytes = setup.signing_bytes()
            old_header = signed_bytes[:1] + signed_bytes[5:]
            snapshot["history"] = [(old_header + PRIVATE_KEYS["X"].sign(old_header)).hex()]
            for schema in (3, 4, 5):
                snapshot["schema"] = schema
                saved = json.dumps(snapshot).encode()
                path.write_bytes(saved)
                with self.subTest(schema=schema), self.assertRaisesRegex(ProtocolError, "schema"):
                    make_match(MID, "X", path=path)
                self.assertEqual(path.read_bytes(), saved)

    def test_saved_attempt_three_never_sends_a_fourth_retry(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "x"
            x = make_match(MID, "X", path=path)
            x.play(now=0)
            snapshot = json.loads(path.read_text())
            snapshot.update(pending=[0, 3, False], retry_at=460)
            path.write_text(json.dumps(snapshot))
            recovered = make_match(MID, "X", path=path, clock=lambda: 100)
            self.assertIsNone(recovered.due(459))
            self.assertIsNone(recovered.due(460))
            self.assertEqual(recovered.pending, Pending(0, 3, True))

    def test_state_write_failure_keeps_previous_state_and_sends_no_ack(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state"
            match = make_match(MID, "O", path=path)
            transport = Capture()
            client = Client(transport)
            client.add(match)
            init = Datagram("local", signed_turn(GAME_ID, MID, 0).encode())
            with patch("mcgp_tictactoe.match.os.replace", side_effect=OSError("disk issue")):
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
                    client.poll(360)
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
