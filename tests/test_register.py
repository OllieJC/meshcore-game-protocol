from copy import deepcopy
import json
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

from mcgp.tic_tac_toe import GAME_ID
from scripts.validate_register import ROOT, check, validate


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "game_register.json").read_text(encoding="utf-8"))

    def test_published_register_and_only_approved_game(self):
        check()
        self.assertEqual(GAME_ID, 0x0010)
        self.assertEqual([g["id"] for g in self.data["games"] if g["status"] == "Registered"],
                         [GAME_ID])
        self.assertEqual([g["id"] for g in self.data["games"]], list(range(16, 26)))

    def test_rejects_bad_allocations(self):
        variants = []
        for bad_id in (-1, 0, 15, 17, 65280, 65535, 65536, 16.0):
            broken = deepcopy(self.data)
            broken["games"][0]["id"] = bad_id
            variants.append(broken)
        duplicate_name = deepcopy(self.data)
        duplicate_name["games"].append(dict(duplicate_name["games"][0], id=26))
        variants.append(duplicate_name)
        no_reservation = deepcopy(self.data)
        no_reservation["games"].pop()
        variants.append(no_reservation)
        bad_range = deepcopy(self.data)
        bad_range["ranges"][3]["first"] -= 1
        variants.append(bad_range)
        bad_evidence = deepcopy(self.data)
        bad_evidence["games"][0]["vectors"] = "does-not-exist.json"
        variants.append(bad_evidence)
        reserved_spec = deepcopy(self.data)
        reserved_spec["games"][1]["specification"] = "games/tic-tac-toe/README.md"
        variants.append(reserved_spec)
        for broken in variants:
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                validate(broken)

    def test_markdown_drift_and_regeneration(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            files = [self.data["games"][0][key] for key in ("specification", "implementation", "vectors")]
            for path in ("game_register.json", "GAME_REGISTER.md", *files):
                (temp / path).parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / path, temp / path)
            markdown = temp / "GAME_REGISTER.md"
            correct = markdown.read_text(encoding="utf-8")
            markdown.write_text(correct.replace("65,254", "65,255"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Markdown register differs"):
                check(root=temp)
            check(root=temp, write=True)
            check(root=temp)
            self.assertEqual(markdown.read_text(encoding="utf-8"), correct)

    def test_markdown_game_hex_examples_match_json_vectors(self):
        folder = ROOT / "games/tic-tac-toe"
        documented = re.findall(r"\| `([0-9a-f]{20,22})` \|", (folder / "README.md").read_text())
        vectors = json.loads((folder / "test-vectors.json").read_text())
        self.assertEqual(documented, [row["frame_hex"] for row in vectors["valid"] if row["signer"] is None])
        signed = re.findall(r"^([0-9a-f]{150})$", (folder / "README.md").read_text(), re.M)
        self.assertEqual(signed, [next(row["frame_hex"] for row in vectors["valid"]
                                       if row["name"] == "X plays centre")])
