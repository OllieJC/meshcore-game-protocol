from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.cpp_tests import compile_driver

GAME = Path(__file__).resolve().parents[2]
VECTORS = json.loads((GAME / "test-vectors.json").read_text())
MID = VECTORS["match_id"]
KEYS = VECTORS["auth"]["public_keys"]


class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.exe = compile_driver(GAME, tmp.name)

    @contextmanager
    def peer(self, role, mode="plain", digest=False, *, o_key=KEYS["O"]):
        with subprocess.Popen([self.exe, role, str(MID), mode, KEYS["X"], o_key, str(int(digest))],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            def command(line):
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
                reply = proc.stdout.readline()
                self.assertTrue(reply, f"C++ client exited during {line!r}")
                return reply.strip()
            try:
                yield command
            finally:
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=5), 0)

    def test_spectator_trace(self):
        with self.peer("S", "required") as spectator:
            for row in VECTORS["spectator_trace"]:
                raw = row["frame_hex"]
                self.assertEqual(spectator("receive " + raw), row["status"])
                self.assertEqual(spectator("state"), f"{row['board']} {row['next_turn']} 0")
                self.assertEqual(spectator("ack " + raw), "-")

    def test_colliding_player_prefixes(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from mcgp.protocol import Frame

        x_key = bytes.fromhex(KEYS["X"])
        o_key = x_key[:-1] + bytes([x_key[-1] ^ 0x80])
        signer = Ed25519PrivateKey.from_private_bytes(bytes(range(32))).sign
        with self.peer("S", o_key=o_key.hex()) as spectator:
            setup = Frame(0x0010, MID, 0, sender=x_key[:4], recipient=x_key[:4])
            self.assertEqual(spectator("receive " + setup.encode().hex()), "ignored")
            for number, body, expected in ((0, b"", "processed"), (1, b"\x04", "processed"),
                                           (2, b"\x00", "ignored")):
                frame = Frame(0x0010, MID, number, body, sender=x_key[:4], recipient=x_key[:4]).sign(signer)
                self.assertEqual(spectator("receive " + frame.encode().hex()), expected)
            self.assertEqual(spectator("state"), "....X.... 2 0")

    def test_open_offer_and_addressed_selection(self):
        vectors = VECTORS["open_match"]
        with self.peer("X", "required", True) as x, self.peer("O", "required", True) as o:
            offer = o("offer")
            self.assertEqual(offer, vectors["invitation"])
            self.assertEqual(x("receive " + offer), "processed")
            self.assertEqual(x("ack " + offer), "-")
            first = x("play 4 -")
            self.assertEqual(first, vectors["join_turn"])
            ack = o("select " + offer + " " + first)
            self.assertEqual(ack, vectors["selection_ack"])
            self.assertEqual(x("receive " + ack), "processed")
            self.assertEqual(o("play 0 -"), vectors["next_turn"])

    def test_standalone_vectors(self):
        for mode in ("plain", "signed"):
            rows = [r["frame_hex"] for r in VECTORS["valid"] if bool(r["signer"]) == (mode == "signed")]
            with self.subTest(mode=mode), self.peer("X", mode) as x, self.peer("O", mode) as o:
                self.assertEqual(x("play -1 -"), rows[0])
                self.assertEqual(o("receive " + rows[0]), "processed")
                self.assertEqual(o("ack " + rows[0]), rows[1])
                self.assertEqual(x("receive " + rows[1]), "processed")
                self.assertEqual(x("play 4 -"), rows[2])
                self.assertEqual(o("receive " + rows[2]), "processed")
                self.assertEqual(x("retry"), rows[3])
                self.assertEqual(o("receive " + rows[3]), "processed")
                self.assertEqual(o("ack " + rows[3]), rows[4])
                self.assertEqual(o("ack " + rows[3]), "-")
                self.assertEqual(o("play 0 -"), rows[5])
                self.assertEqual(x("receive " + rows[5]), "processed")
                self.assertEqual(x("state"), "O...X.... 3 0")

    def test_mixed_signing_reply_sequence(self):
        with self.peer("X") as x, self.peer("O", "signed") as o:
            setup = x("play -1 -")
            self.assertEqual(o("receive " + setup), "processed")
            self.assertEqual(x("receive " + o("ack " + setup)), "processed")
            last_turn = None
            for row in VECTORS["reply_sequence"]:
                sender, receiver = (x, o) if row["sender"] == "X" else (o, x)
                raw = bytes.fromhex(row["frame_hex"])
                if row["effect"] == "ACK":
                    sent = sender("ack " + last_turn)
                else:
                    addressed = bool(raw[0] & 4)
                    target = raw[6:10].hex() if addressed else "-"
                    sent = sender(f"play {raw[16 if addressed else 12]} {target}")
                    last_turn = sent
                self.assertEqual(sent, row["frame_hex"])
                self.assertEqual(receiver("receive " + sent), "processed")
            self.assertEqual(x("state"), "OO.XX.... 5 0")
            self.assertEqual(o("state"), "OO.XX.... 5 1")

    def test_required_signatures_reject_wrong_key_tampering_and_unsigned_frames(self):
        signed = VECTORS["valid"][0]["frame_hex"]
        unsigned = VECTORS["valid"][6]["frame_hex"]
        with self.peer("S", "required") as spectator:
            for raw in (unsigned, signed[:-2] + "ff"):
                self.assertEqual(spectator("receive " + raw), "ignored")
            self.assertEqual(spectator("state"), "......... 0 0")
        with self.peer("X", "signed") as x, self.peer("O", "required") as o:
            setup = x("play -1 -")
            self.assertEqual(o("receive " + setup), "processed")
            ack = o("ack " + setup)
            self.assertEqual(x("receive " + ack), "processed")
            # A different contact signs exactly the expected bytes.
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            raw = bytes.fromhex(x("play 4 -"))
            wrong_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64)))
            wrong_move = raw[:-64] + wrong_key.sign(raw[:-64])
            self.assertEqual(o("receive " + wrong_move.hex()), "ignored")
            self.assertEqual(o("state"), "......... 1 0")

    def test_digest_replies_between_python_and_cpp(self):
        from dataclasses import replace
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from mcgp.protocol import Frame
        from mcgp_tictactoe.match import Match

        private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        for mode in ("plain", "required"):
            signed = mode == "required"
            rows = {r["name"].split(" (")[0]: r["frame_hex"] for r in VECTORS["valid"]
                    if "ack_digest" in r and bool(r["signer"]) == signed}
            with self.subTest(mode=mode), self.peer("O", mode, digest=True) as o:
                x = Match(MID, "X", send_ack_digest=True, x_key=bytes.fromhex(KEYS["X"]),
                          o_key=bytes.fromhex(KEYS["O"]), require_signatures=signed,
                          signer=private.sign if signed else None)
                def send(frame):
                    return o("receive " + frame.encode().hex())

                recipient = bytes.fromhex(KEYS["O"][:8])
                setup = x.play(recipient=recipient)
                self.assertEqual(send(setup), "processed")
                ack = o("ack " + setup.encode().hex())
                self.assertEqual(ack, rows["O ACKs setup with digest"])
                x.receive(Frame.decode(bytes.fromhex(ack)))
                move = x.play(4, recipient=recipient)
                self.assertEqual(send(move), "processed")
                self.assertEqual(o("ack " + move.encode().hex()), rows["O ACKs centre with digest"])
                reply = o("play 0 " + KEYS["X"][:8])
                self.assertEqual(reply, rows["O plays top-left and includes the centre digest"])
                ack = x.receive(Frame.decode(bytes.fromhex(reply)), defer_ack=False)
                self.assertEqual(ack.encode().hex(), rows["X ACKs top-left with digest"])
                next_move = x.play(3)
                for frame in (ack, next_move):
                    bad = replace(frame, ack_digest=frame.ack_digest ^ 0x01000000)
                    if signed:
                        bad = bad.sign(private.sign)
                    self.assertEqual(send(bad), "ignored")
                    self.assertEqual(o("state"), "O...X.... 3 1")
                self.assertEqual(send(next_move), "processed")
                self.assertEqual(send(ack), "ignored")
                self.assertEqual(o("state"), "O..XX.... 4 0")

    def test_python_and_cpp_finish_each_published_match(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from mcgp.protocol import Frame
        from mcgp_tictactoe.match import Match

        private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        for row in VECTORS["matches"]:
            with self.subTest(row["name"]), self.peer("O", "required") as o:
                x = Match(MID, "X", x_key=bytes.fromhex(KEYS["X"]), o_key=bytes.fromhex(KEYS["O"]),
                          signer=private.sign, require_signatures=True)
                raw = x.play().encode().hex()
                self.assertEqual(o("receive " + raw), "processed")
                x.receive(Frame.decode(bytes.fromhex(o("ack " + raw))))
                for turn, cell in enumerate(row["cells"], 1):
                    if turn % 2:
                        raw = x.play(cell).encode().hex()
                        self.assertEqual(o("receive " + raw), "processed")
                        if x.result:
                            x.receive(Frame.decode(bytes.fromhex(o("ack " + raw))))
                    else:
                        raw = bytes.fromhex(o(f"play {cell} -"))
                        ack = x.receive(Frame.decode(raw))
                        if ack:
                            self.assertEqual(o("receive " + ack.encode().hex()), "processed")
                self.assertEqual((x.board, x.result, x.pending), (row["board"], row["result"], None))
                self.assertEqual(o("state"), f"{row['board']} {len(row['cells']) + 1} 0 {row['result']}")
