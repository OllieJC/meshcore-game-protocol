import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.cpp_tests import compile_driver

COMPONENT = Path(__file__).resolve().parents[2]


class CodecTests(unittest.TestCase):
    def test_published_vectors(self):
        vectors = json.loads((COMPONENT / "test-vectors.json").read_text())
        keys = vectors["auth"]["public_keys"]
        lines = []
        for v in vectors["valid"]:
            fields = ("valid", v["frame_hex"], keys.get(v["signer"], "-"), v["sender_hex"], v["game_id"],
                      v["match_id"], v["turn"], v["operation"], v["recipient_hex"] or "-",
                      v["attempt"], v["body_hex"] or "-", v["signature_hex"] or "-",
                      v.get("ack_digest", -1), v.get("acknowledged_body_hex") or "-")
            lines.append(" ".join(map(str, fields)))
        lines.extend("invalid " + v["frame_hex"] for v in vectors["invalid"])
        lines.extend(f"bad-signature {v['frame_hex']} {keys[v['expected_signer']]}"
                     for v in vectors["invalid_signatures"])
        with TemporaryDirectory() as tmp:
            exe = compile_driver(COMPONENT, tmp)
            subprocess.run([exe], input="\n".join(lines), text=True, check=True)
