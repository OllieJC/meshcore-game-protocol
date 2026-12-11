from copy import deepcopy
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

from scripts.validate_register import ROOT, check, validate


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "game_register.json").read_text(encoding="utf-8"))

    def test_published_register_and_only_approved_game(self):
        check()
        self.assertEqual([g["id"] for g in self.data["games"] if g["status"] == "Registered"],
                         [0x0010])
        self.assertEqual(self.data["games"][-1]["id"], 0x0011)
        self.assertEqual(self.data["games"][-1]["status"], "...")

    def test_rejects_bad_allocations(self):
        variants = []
        for bad_id in (-1, 0, 15, 17, 65280, 65535, 65536, 16.0):
            broken = deepcopy(self.data)
            broken["games"][0]["id"] = bad_id
            variants.append(broken)
        duplicate_name = deepcopy(self.data)
        duplicate_name["games"].insert(-1, dict(duplicate_name["games"][0], id=17))
        duplicate_name["games"][-1]["id"] = 18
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
        for field, value in (("id", 16), ("id", 65535), ("id", 20), ("status", "Registered"),
                             ("implementation", "missing.py")):
            broken = deepcopy(self.data)
            broken["games"][-1][field] = value
            variants.append(broken)
        for broken in variants:
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                validate(broken)

    def test_adding_a_registration_moves_the_template(self):
        entries = self.data["games"]
        entries.insert(-1, dict(entries[0], id=17, name="Example game"))
        entries[-1]["id"] = 18
        validate(self.data)

    def test_markdown_drift_and_regeneration(self):
        with TemporaryDirectory() as directory:
            temp = Path(directory)
            entry = self.data["games"][0]
            files = [entry["specification"], entry["vectors"], entry["implementation"]]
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
