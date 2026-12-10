import json
from pathlib import Path
import re
import unittest

from mcgp.protocol import Frame, payload_digest
from game_fixtures import PUBLIC_KEYS, seal


class GameVectorTests(unittest.TestCase):
    def test_all_game_encodings(self):
        vectors = json.loads((Path(__file__).resolve().parents[2] / "test-vectors.json").read_text())
        self.assertEqual(vectors["auth"]["public_keys"], {k: v.hex() for k, v in PUBLIC_KEYS.items()})
        for row in vectors["valid"]:
            with self.subTest(row["name"]):
                raw = bytes.fromhex(row["frame_hex"])
                frame = Frame.decode(raw)
                self.assertEqual((frame.game_id, frame.match_id, frame.turn, frame.operation,
                                  frame.ack_requested, frame.attempt, frame.body.hex(), frame.signature.hex()),
                                 (row["game_id"], row["match_id"], row["turn"], row["operation"],
                                  row["ack_requested"], row["attempt"], row["body_hex"], row["signature_hex"]))
                self.assertEqual(frame.ack_digest, row.get("ack_digest"))
                if frame.ack_digest is not None:
                    self.assertEqual(frame.ack_digest, payload_digest(bytes.fromhex(row["acknowledged_body_hex"])))
                self.assertEqual(frame.encode(), raw)
                if row["signer"]:
                    self.assertEqual(frame.signing_bytes().hex(), row["signing_bytes_hex"])
                    self.assertEqual(seal(frame, row["signer"]), frame)

    def test_markdown_game_hex_examples_match_json_vectors(self):
        folder = Path(__file__).resolve().parents[2]
        documented = re.findall(r"\| `([0-9a-f]+)` \|", (folder / "README.md").read_text())
        vectors = json.loads((folder / "test-vectors.json").read_text())
        self.assertEqual(documented, [row["frame_hex"] for row in vectors["valid"] if row["signer"] is None])
        signed = re.findall(r"^([0-9a-f]{150})$", (folder / "README.md").read_text(), re.M)
        self.assertEqual(signed, [next(row["frame_hex"] for row in vectors["valid"]
                                       if row["name"] == "X plays centre")])
