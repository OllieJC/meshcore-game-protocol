import json
from pathlib import Path
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

from mcgp.protocol import Frame, MAX_BODY, MAX_FRAME, MAX_MATCH_ID, MAX_TURN, Operation
from mcgp.protocol import MIN_FRAME, MAX_SIGNED_BODY, SIGNATURE_SIZE, SIGNED, ProtocolError, WIRE_VERSION
from mcgp.protocol import ACK_DIGEST, new_match_id, payload_digest

from wire_fixtures import PRIVATE_KEYS, PUBLIC_KEYS, seal

VECTORS = Path(__file__).resolve().parents[2] / "test-vectors.json"
MID = 0x12345678


class CodecTests(unittest.TestCase):
    def test_published_vectors(self):
        vectors = json.loads(VECTORS.read_text(encoding="utf-8"))
        self.assertEqual(vectors["wire_version"], WIRE_VERSION)
        auth = vectors["auth"]
        self.assertEqual({role: key.hex() for role, key in PUBLIC_KEYS.items()}, auth["public_keys"])
        for vector in vectors["valid"]:
            with self.subTest(vector["name"]):
                frame = Frame(
                    vector["game_id"], vector["match_id"], vector["turn"],
                    bytes.fromhex(vector["body_hex"]), Operation(vector["operation"]),
                    vector["ack_requested"], vector["attempt"],
                    bytes.fromhex(vector["signature_hex"]), vector.get("ack_digest"),
                )
                if frame.ack_digest is not None:
                    body = bytes.fromhex(vector["acknowledged_body_hex"])
                    self.assertEqual(payload_digest(body), frame.ack_digest)
                if frame.signature:
                    self.assertEqual(frame.signing_bytes().hex(), vector["signing_bytes_hex"])
                    self.assertEqual(frame.encode()[:-64], frame.signing_bytes())
                    self.assertEqual(seal(frame, vector["signer"]), frame)
                else:
                    self.assertIsNone(vector["signer"])
                self.assertEqual(frame.encode().hex(), vector["frame_hex"])
                self.assertEqual(Frame.decode(bytes.fromhex(vector["frame_hex"])), frame)
        for vector in vectors.get("invalid", ()):
            with self.subTest(vector["name"]), self.assertRaises(ProtocolError):
                Frame.decode(bytes.fromhex(vector["frame_hex"]))

    def test_invalid_signature_vectors_are_structurally_valid(self):
        vectors = json.loads(VECTORS.read_text())
        for row in vectors["invalid_signatures"]:
            frame = Frame.decode(bytes.fromhex(row["frame_hex"]))
            key = PRIVATE_KEYS[row["expected_signer"]].public_key()
            with self.subTest(row=row["name"]), self.assertRaises(InvalidSignature):
                key.verify(frame.signature, frame.signing_bytes())

    def test_only_the_flag_selects_the_trailer(self):
        body = bytes(range(64))
        frame = Frame(0xFF00, MID, 0, body)
        self.assertEqual(Frame.decode(frame.encode()).body, body)
        signed = seal(frame, "A")
        self.assertEqual(Frame.decode(signed.encode()).body, body)
        for invalid in (b"", bytes(63), bytes(65)):
            with self.assertRaises(ProtocolError):
                frame.sign(lambda message: invalid)

    def test_all_flag_bytes(self):
        base = Frame(0xFF00, MID, 2).encode()
        valid = {bit | low for bit in (0, ACK_DIGEST, SIGNED, SIGNED | ACK_DIGEST)
                 for low in (0, 4, 5, 6, 7, 8, 9, 10, 11)}
        for flags in range(256):
            with self.subTest(flags=flags):
                raw = bytes([flags]) + base[1:]
                raw += bytes(4 if flags & ACK_DIGEST else 0) + bytes(64 if flags & SIGNED else 0)
                if flags in valid:
                    frame = Frame.decode(raw)
                    self.assertEqual(frame.operation, (flags >> 3) & 1)
                    self.assertEqual(frame.ack_digest, 0 if flags & ACK_DIGEST else None)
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
                    frame = Frame(game_id, match_id, turn, signature=bytes(SIGNATURE_SIZE))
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
                       {"operation": 0}, {"ack_requested": 1}, {"body": bytearray()},
                       {"signature": b"x" * 63}, {"signature": b"x" * 65}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProtocolError):
                Frame(16, MID, 0, **kwargs)

    def test_maximum_body_and_truncated_frame(self):
        for size, signature in ((MAX_BODY, b""), (MAX_SIGNED_BODY, bytes(SIGNATURE_SIZE))):
            frame = Frame(0xFFFE, MID, MAX_TURN, b"x" * size, signature=signature)
            self.assertEqual(len(frame.encode()), MAX_FRAME)
            self.assertEqual(Frame.decode(frame.encode()), frame)
        with self.assertRaises(ProtocolError):
            seal(Frame(0xFFFE, MID, 1, b"x" * (MAX_SIGNED_BODY + 1)), "A")
        with self.assertRaises(ProtocolError):
            Frame(0xFFFE, MID, 1, b"x" * (MAX_SIGNED_BODY + 1), signature=bytes(64))
        with self.assertRaises(ProtocolError):
            Frame(0xFFFE, MID, 1, b"x" * (MAX_BODY + 1))
        for raw in (frame.encode() + b"x", "frame", None, bytearray(frame.encode()),
                    *(frame.encode()[:size] for size in range(MIN_FRAME + SIGNATURE_SIZE))):
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                Frame.decode(raw)

    def test_digest_budget_and_retries(self):
        for sig in (b"", bytes(64)):
            limit = 87 if sig else 151
            frame = Frame(0xff00, MID, 2, bytes(limit), signature=sig, ack_digest=0xFFFFFFFF)
            self.assertEqual(len(frame.encode()), MAX_FRAME)
            self.assertEqual(Frame.decode(frame.encode()), frame)
            with self.assertRaises(ProtocolError):
                Frame(0xff00, MID, 2, bytes(limit + 1), signature=sig, ack_digest=255)
        with self.assertRaises(ProtocolError):
            Frame(0xff00, MID, 2, bytes(88), ack_digest=0).signing_bytes()
        for digest in (True, -1, 0x100000000, b"x"):
            with self.assertRaises(ProtocolError):
                Frame(0xff00, MID, 1, ack_digest=digest)
        turn = seal(Frame(0xff00, MID, 2, bytes.fromhex("ff02"), ack_requested=True, ack_digest=255), "A")
        retry = turn.retry(1, PRIVATE_KEYS["A"].sign)
        self.assertEqual(retry.ack_digest, 255)
        self.assertNotEqual(turn.signature, retry.signature)
        self.assertEqual(retry.ack(b"game data", include_digest=True).ack_digest, 0x3CF38EA1)
        self.assertIsNone(retry.ack().ack_digest)
        with self.assertRaises(ProtocolError):
            retry.ack(include_digest="no")

    def test_attempts_and_ack_payload(self):
        frame = seal(Frame(0xFF00, MID, 1, b"\x04", ack_requested=True), "A")
        with self.assertRaises(ProtocolError):
            frame.retry(1)
        for attempt in range(4):
            self.assertEqual(frame.attempt, attempt)
            ack = frame.ack(b"\x0e")
            self.assertEqual(ack, Frame(0xFF00, MID, 1, b"\x0e", Operation.ACK, attempt=attempt))
            if attempt < 3:
                next_frame = frame.retry(attempt + 1, PRIVATE_KEYS["A"].sign)
                self.assertEqual(frame.encode()[1:-64], next_frame.encode()[1:-64])
                self.assertNotEqual(frame.signature, next_frame.signature)
                frame = next_frame
        with self.assertRaises(ProtocolError):
            frame.retry(4)
        with self.assertRaises(ProtocolError):
            frame.ack().ack()
        with self.assertRaises(ProtocolError):
            Frame(16, MID, 1).retry(1)

    @patch("mcgp.protocol.secrets.randbelow", side_effect=[0, MAX_MATCH_ID - 1])
    def test_random_id_avoids_known_collisions(self, randbelow):
        self.assertEqual(new_match_id({1}), MAX_MATCH_ID)
        self.assertEqual(randbelow.call_count, 2)
