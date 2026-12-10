import json
from pathlib import Path
import unittest
from unittest.mock import patch

from mcgp.protocol import Frame, MAX_BODY, MAX_FRAME, MAX_MATCH_ID, MAX_TURN, Operation
from mcgp.protocol import ProtocolError, WIRE_VERSION, new_match_id

ROOT = Path(__file__).resolve().parents[1]
MID = 0x12345678


class CodecTests(unittest.TestCase):
    def test_published_vectors(self):
        for path in ("tests/vectors.json", "games/tic-tac-toe/test-vectors.json"):
            vectors = json.loads((ROOT / path).read_text(encoding="utf-8"))
            self.assertEqual(vectors["wire_version"], WIRE_VERSION)
            for vector in vectors["valid"]:
                with self.subTest(vector["name"]):
                    frame = Frame(
                        vector["game_id"], vector["match_id"], vector["turn"],
                        bytes.fromhex(vector["body_hex"]), Operation(vector["operation"]),
                        vector["ack_requested"], vector["attempt"],
                    )
                    self.assertEqual(frame.encode().hex(), vector["frame_hex"])
                    self.assertEqual(Frame.decode(bytes.fromhex(vector["frame_hex"])), frame)
            for vector in vectors.get("invalid", ()):
                with self.subTest(vector["name"]), self.assertRaises(ProtocolError):
                    Frame.decode(bytes.fromhex(vector["frame_hex"]))

    def test_all_flag_bytes(self):
        base = Frame(0xFF00, MID, 0).encode()
        valid = {0x00, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B}
        for flags in range(256):
            with self.subTest(flags=flags):
                raw = bytes([flags]) + base[1:]
                if flags in valid:
                    frame = Frame.decode(raw)
                    self.assertEqual(frame.operation, (flags >> 3) & 7)
                    self.assertEqual(frame.ack_requested, bool(flags & 4))
                    self.assertEqual(frame.attempt, flags & 3)
                    self.assertEqual(frame.encode(), raw)
                else:
                    with self.assertRaises(ProtocolError):
                        Frame.decode(raw)

    def test_boundaries_and_strict_types(self):
        for game_id in (0x0010, 0x0019, 0x001A, 0xFEFF, 0xFF00, 0xFFFE):
            for match_id in (1, MAX_MATCH_ID):
                for turn in (0, 1, 255, 256, 65535, 65536, MAX_TURN):
                    frame = Frame(game_id, match_id, turn)
                    self.assertEqual(Frame.decode(frame.encode()), frame)
        for game_id in (*range(16), -1, 65535, 65536, True, "16", 16.0):
            with self.subTest(game_id=game_id), self.assertRaises(ProtocolError):
                Frame(game_id, MID, 0)
        for match_id in (-1, 0, MAX_MATCH_ID + 1, True, 1.0):
            with self.subTest(match_id=match_id), self.assertRaises(ProtocolError):
                Frame(16, match_id, 0)
        for turn in (-1, MAX_TURN + 1, False, 0.0):
            with self.subTest(turn=turn), self.assertRaises(ProtocolError):
                Frame(16, MID, turn)
        for kwargs in ({"attempt": -1}, {"attempt": 4}, {"attempt": True},
                       {"operation": 0}, {"ack_requested": 1}, {"body": bytearray()}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProtocolError):
                Frame(16, MID, 0, **kwargs)

    def test_maximum_body_and_truncated_frame(self):
        frame = Frame(0xFFFE, MID, MAX_TURN, b"x" * MAX_BODY)
        self.assertEqual(len(frame.encode()), MAX_FRAME)
        self.assertEqual(Frame.decode(frame.encode()), frame)
        with self.assertRaises(ProtocolError):
            Frame(0xFFFE, MID, 1, b"x" * (MAX_BODY + 1))
        for raw in (frame.encode() + b"x", "frame", None, bytearray(frame.encode()),
                    *(frame.encode()[:size] for size in range(10))):
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                Frame.decode(raw)

    def test_attempts_and_ack_payload(self):
        frame = Frame(0xFF00, MID, 1, b"\x04", ack_requested=True)
        for attempt in range(4):
            self.assertEqual(frame.attempt, attempt)
            ack = frame.ack(b"\x0e")
            self.assertEqual(ack, Frame(0xFF00, MID, 1, b"\x0e", Operation.ACK, attempt=attempt))
            if attempt < 3:
                next_frame = frame.retry()
                self.assertEqual(frame.encode()[1:], next_frame.encode()[1:])
                frame = next_frame
        with self.assertRaises(ProtocolError):
            frame.retry()
        with self.assertRaises(ProtocolError):
            frame.ack().ack()
        with self.assertRaises(ProtocolError):
            Frame(16, MID, 1).retry()

    @patch("mcgp.protocol.secrets.randbelow", side_effect=[0, MAX_MATCH_ID - 1])
    def test_random_id_avoids_known_collisions(self, randbelow):
        self.assertEqual(new_match_id({1}), MAX_MATCH_ID)
        self.assertEqual(randbelow.call_count, 2)
