import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

from mcgp.protocol import Frame, MAX_BODY, MAX_FRAME, MAX_MATCH_ID, MAX_TURN, Operation
from mcgp.protocol import MIN_FRAME, MAX_SIGNED_BODY, SIGNATURE_SIZE, SIGNED, ProtocolError, WIRE_VERSION
from mcgp.protocol import ACK_DIGEST, new_match_id, payload_digest, sender_prefix

from wire_fixtures import PRIVATE_KEYS, PUBLIC_KEYS, seal

VECTORS = Path(__file__).resolve().parents[2] / "test-vectors.json"
MID = 0x5678
A = PUBLIC_KEYS["A"][:4]
B = PUBLIC_KEYS["B"][:4]


class CodecTests(unittest.TestCase):
    def test_sender_is_four_raw_key_bytes_on_every_packet(self):
        key = bytes.fromhex("00fe0180") + bytes(range(28))
        prefix = sender_prefix(key)
        self.assertEqual(prefix, key[:4])
        move = Frame(0x1234, MID, 0x0203, sender=prefix)
        self.assertEqual(move.encode().hex(), "000000fe0180341278560302")
        self.assertEqual(Frame.decode(move.encode()).sender, prefix)
        self.assertEqual(move.retry(1).sender, prefix)
        self.assertEqual(move.ack(sender=B).sender, B)
        self.assertEqual(Frame.decode(move.ack(sender=bytes(4)).encode()).sender, bytes(4))
        with self.assertRaises(TypeError):
            Frame(0x1234, MID, 0)
        with self.assertRaises(TypeError):
            move.ack()
        for invalid in (None, bytes(3), bytes(5), bytearray(4), 0):
            with self.subTest(invalid=invalid), self.assertRaises(ProtocolError):
                Frame(0x1234, MID, 0, sender=invalid)
        for invalid in (bytes(31), bytes(33), bytearray(32)):
            with self.subTest(invalid=invalid), self.assertRaises(ProtocolError):
                sender_prefix(invalid)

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
                    vector["attempt"],
                    bytes.fromhex(vector["signature_hex"]), vector.get("ack_digest"),
                    sender=bytes.fromhex(vector["sender_hex"]),
                    recipient=bytes.fromhex(vector["recipient_hex"]) if vector["recipient_hex"] else None,
                )
                if frame.ack_digest is not None:
                    body = bytes.fromhex(vector["acknowledged_body_hex"])
                    self.assertEqual(payload_digest(body), frame.ack_digest)
                if frame.signature:
                    self.assertEqual(frame.sender, sender_prefix(PUBLIC_KEYS[vector['signer']]))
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

    def test_wire_spec_examples_match_published_vectors(self):
        spec = VECTORS.with_name("README.md").read_text()
        examples = re.findall(r"^([0-9a-f |]+?) {2,}(?:TURN|ACK)\b", spec, re.MULTILINE)
        self.assertTrue(examples, "no wire examples found")
        published = {row["frame_hex"] for row in json.loads(VECTORS.read_text())["valid"]}
        for example in examples:
            with self.subTest(example=example):
                raw = bytes.fromhex(example.replace("|", " "))
                self.assertIn(raw.hex(), published)
                self.assertEqual(Frame.decode(raw).encode(), raw)

    def test_invalid_signature_vectors_are_structurally_valid(self):
        vectors = json.loads(VECTORS.read_text())
        for row in vectors["invalid_signatures"]:
            frame = Frame.decode(bytes.fromhex(row["frame_hex"]))
            key = PRIVATE_KEYS[row["expected_signer"]].public_key()
            with self.subTest(row=row["name"]), self.assertRaises(InvalidSignature):
                key.verify(frame.signature, frame.signing_bytes())

    def test_only_the_flag_selects_the_trailer(self):
        body = bytes(range(64))
        frame = Frame(0xFF00, MID, 0, body, sender=A)
        self.assertEqual(Frame.decode(frame.encode()).body, body)
        signed = seal(frame, "A")
        self.assertEqual(Frame.decode(signed.encode()).body, body)
        for invalid in (b"", bytes(63), bytes(65)):
            with self.assertRaises(ProtocolError):
                frame.sign(lambda message: invalid)

    def test_all_flag_words(self):
        base = Frame(0xFF00, MID, 2, sender=A).encode()
        valid = range(64)
        for flags in range(65536):
            with self.subTest(flags=flags):
                raw = flags.to_bytes(2, "little") + base[2:6] + (bytes(4) if flags & 4 else b"") + base[6:]
                raw += bytes(4 if flags & ACK_DIGEST else 0) + bytes(64 if flags & SIGNED else 0)
                if flags in valid:
                    frame = Frame.decode(raw)
                    self.assertEqual(frame.operation, (flags >> 3) & 1)
                    self.assertEqual(frame.ack_digest, 0 if flags & ACK_DIGEST else None)
                    self.assertEqual(frame.recipient, bytes(4) if flags & 4 else None)
                    self.assertEqual(frame.attempt, flags & 3)
                    self.assertEqual(frame.encode(), raw)
                else:
                    with self.assertRaises(ProtocolError):
                        Frame.decode(raw)

    def test_boundaries_and_strict_types(self):
        for game_id in (0x0010, 0x0019, 0x001A, 0xFEFF, 0xFF00, 0xFFFE):
            for match_id in (1, MAX_MATCH_ID):
                for turn in (0, 1, 255, 256, 65534, MAX_TURN):
                    frame = Frame(game_id, match_id, turn, signature=bytes(SIGNATURE_SIZE), sender=A)
                    self.assertEqual(Frame.decode(frame.encode()), frame)
        for game_id in (*range(16), -1, 65535, 65536, True, "16", 16.0):
            with self.subTest(game_id=game_id), self.assertRaises(ProtocolError):
                Frame(game_id, MID, 0, sender=A)
        for match_id in (-1, 0, MAX_MATCH_ID + 1, True, 1.0):
            with self.subTest(match_id=match_id), self.assertRaises(ProtocolError):
                Frame(16, match_id, 0, sender=A)
        for turn in (-1, MAX_TURN + 1, False, 0.0):
            with self.subTest(turn=turn), self.assertRaises(ProtocolError):
                Frame(16, MID, turn, sender=A)
        for kwargs in ({"attempt": -1}, {"attempt": 4}, {"attempt": True},
                       {"operation": 0}, {"recipient": 1}, {"recipient": b""}, {"recipient": bytes(5)}, {"recipient": bytearray(4)}, {"body": bytearray()},
                       {"signature": b"x" * 63}, {"signature": b"x" * 65}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProtocolError):
                Frame(16, MID, 0, sender=A, **kwargs)

    def test_maximum_body_and_truncated_frame(self):
        for size, signature in ((MAX_BODY, b""), (MAX_SIGNED_BODY, bytes(SIGNATURE_SIZE))):
            frame = Frame(0xFFFE, MID, MAX_TURN, b"x" * size, signature=signature, sender=A)
            self.assertEqual(len(frame.encode()), MAX_FRAME)
            self.assertEqual(Frame.decode(frame.encode()), frame)
        with self.assertRaises(ProtocolError):
            seal(Frame(0xFFFE, MID, 1, b"x" * (MAX_SIGNED_BODY + 1), sender=A), "A")
        with self.assertRaises(ProtocolError):
            Frame(0xFFFE, MID, 1, b"x" * (MAX_SIGNED_BODY + 1), signature=bytes(64), sender=A)
        with self.assertRaises(ProtocolError):
            Frame(0xFFFE, MID, 1, b"x" * (MAX_BODY + 1), sender=A)
        for raw in (frame.encode() + b"x", "frame", None, bytearray(frame.encode()),
                    *(frame.encode()[:size] for size in range(MIN_FRAME + SIGNATURE_SIZE))):
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                Frame.decode(raw)

    def test_addressed_header_and_limits(self):
        for sig in (b"", bytes(64)):
            for crc in (None, 0):
                limit = 165 - 16 - len(sig) - (4 if crc is not None else 0)
                turn = Frame(0x1234, MID, 2, bytes(limit), sender=A, recipient=B, signature=sig, ack_digest=crc)
                self.assertEqual(len(turn.encode()), 165)
                self.assertEqual(turn.encode()[2:16], A + B + bytes.fromhex("341278560200"))
                self.assertEqual(Frame.decode(turn.encode()), turn)
                with self.assertRaises(ProtocolError):
                    Frame(0x1234, MID, 2, bytes(limit+1), sender=A, recipient=B, signature=sig, ack_digest=crc)
                self.assertEqual(turn.ack(sender=B).recipient, A)
                with self.assertRaises(ProtocolError):
                    turn.ack(sender=A)
        addressed = Frame(16, MID, 1, sender=A, recipient=bytes(4))
        self.assertEqual(addressed.encode()[0], 4)
        self.assertEqual(addressed.retry(1).recipient, bytes(4))
        with self.assertRaises(ProtocolError):
            Frame(16, MID, 2, bytes(82), sender=A, recipient=B, ack_digest=0).signing_bytes()

    def test_digest_budget_and_retries(self):
        for sig in (b"", bytes(64)):
            limit = 85 if sig else 149
            frame = Frame(0xff00, MID, 2, bytes(limit), signature=sig, ack_digest=0xFFFFFFFF, sender=A)
            self.assertEqual(len(frame.encode()), MAX_FRAME)
            self.assertEqual(Frame.decode(frame.encode()), frame)
            with self.assertRaises(ProtocolError):
                Frame(0xff00, MID, 2, bytes(limit + 1), signature=sig, ack_digest=255, sender=A)
        with self.assertRaises(ProtocolError):
            Frame(0xff00, MID, 2, bytes(86), ack_digest=0, sender=A).signing_bytes()
        for digest in (True, -1, 0x100000000, b"x"):
            with self.assertRaises(ProtocolError):
                Frame(0xff00, MID, 1, ack_digest=digest, sender=A)
        turn = seal(Frame(0xff00, MID, 2, bytes.fromhex("ff02"), ack_digest=255, sender=A), "A")
        retry = turn.retry(1, PRIVATE_KEYS["A"].sign)
        self.assertEqual(retry.ack_digest, 255)
        self.assertNotEqual(turn.signature, retry.signature)
        self.assertEqual(retry.ack(b"game data", include_digest=True, sender=B).ack_digest, 0x3CF38EA1)
        self.assertIsNone(retry.ack(sender=B).ack_digest)
        with self.assertRaises(ProtocolError):
            retry.ack(include_digest="no", sender=B)

    def test_attempts_and_ack_payload(self):
        frame = seal(Frame(0xFF00, MID, 1, b"\x04", sender=A), "A")
        with self.assertRaises(ProtocolError):
            frame.retry(1)
        for attempt in range(4):
            self.assertEqual(frame.attempt, attempt)
            ack = frame.ack(b"\x0e", sender=B)
            self.assertEqual(ack, Frame(0xFF00, MID, 1, b"\x0e", Operation.ACK, attempt=attempt, sender=B))
            if attempt < 3:
                next_frame = frame.retry(attempt + 1, PRIVATE_KEYS["A"].sign)
                self.assertEqual(frame.encode()[1:-64], next_frame.encode()[1:-64])
                self.assertNotEqual(frame.signature, next_frame.signature)
                frame = next_frame
        with self.assertRaises(ProtocolError):
            frame.retry(4)
        with self.assertRaises(ProtocolError):
            frame.ack(sender=B).ack(sender=B)
        self.assertEqual(Frame(16, MID, 1, sender=A).retry(1).attempt, 1)

    def test_sender_id_space_exhaustion(self):
        self.assertEqual(new_match_id(range(1, 65535)), 65535)
        with self.assertRaises(ProtocolError):
            new_match_id(range(1, 65536))

    @patch("mcgp.protocol.secrets.randbelow", side_effect=[0, MAX_MATCH_ID - 1])
    def test_random_id_avoids_known_collisions(self, randbelow):
        self.assertEqual(new_match_id({1}), MAX_MATCH_ID)
        self.assertEqual(randbelow.call_count, 2)
