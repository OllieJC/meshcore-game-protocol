"""Check the allocation policy and synchronise the generated Markdown tables."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BEGIN, END = "<!-- BEGIN GENERATED REGISTER -->", "<!-- END GENERATED REGISTER -->"
RANGES = (
    (0x0000, 0x000F, "Reserved for future protocol-level use"),
    (0x0010, 0x0019, "Initial game allocations"),
    (0x001A, 0xFEFF, "Available for permanent game registration"),
    (0xFF00, 0xFFFE, "Experimental, private and testing use"),
    (0xFFFF, 0xFFFF, "Reserved"),
)
EVIDENCE = {"specification", "implementation", "vectors"}


def _unique_object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON object property")
    return result


def _check_path(path: str, root: Path) -> None:
    if not isinstance(path, str) or not re.fullmatch(r"[-\w./:@?%&=+#]+", path):
        raise ValueError(f"invalid evidence link {path!r}")
    url = urlsplit(path)
    if url.scheme == "https" and url.hostname and url.hostname.strip(".") and url.username is None:
        return
    root = root.resolve()
    destination = (root / path).resolve()
    if path.startswith("/") or not destination.is_relative_to(root) or not destination.is_file():
        raise ValueError(f"missing local evidence file {path!r}")


def validate(data: dict, root: Path = ROOT) -> None:
    """Reject IDs, reservations, ranges and evidence inconsistent with the register policy."""
    if (set(data) != {"schema_version", "ranges", "games"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1):
        raise ValueError("invalid register schema")
    expected = [{"first": first, "last": last, "purpose": purpose} for first, last, purpose in RANGES]
    if data["ranges"] != expected or any(
            type(row[field]) is not int for row in data["ranges"] for field in ("first", "last")):
        raise ValueError("allocation ranges differ from the protocol")
    ids: set[int] = set()
    names: set[str] = set()
    previous = 0
    entries = data["games"]
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise ValueError("games must be a list of entries")
    if len(entries) < 2 or entries[-1].get("status") != "...":
        raise ValueError("missing next-entry template")
    for entry in entries[:-1]:
        game_id, name, status = entry["id"], entry["name"], entry["status"]
        if type(game_id) is not int or not 0x0010 <= game_id <= 0xFEFF:
            raise ValueError(f"invalid permanent Game ID {game_id!r}")
        if game_id in ids or game_id <= previous:
            raise ValueError(f"duplicate or unordered Game ID 0x{game_id:04X}")
        ids.add(game_id)
        previous = game_id
        if not isinstance(name, str) or not re.fullmatch(r"[\w ()'.+!\-]+", name) or name != name.strip():
            raise ValueError(f"invalid game name {name!r}")
        if name.casefold() in names:
            raise ValueError(f"duplicate game name {name}")
        names.add(name.casefold())
        if game_id == 0x0010 and name != "Tic-tac-toe (Noughts and Crosses)":
            raise ValueError("registered Game ID 0x0010 changed")
        fields = {"id", "name", "status"}
        if status not in ("Registered", "Retired") or set(entry) != fields | EVIDENCE:
            raise ValueError(f"invalid status or missing evidence for {name}")
        for key in EVIDENCE:
            _check_path(entry[key], root)
    if 0x0010 not in ids:
        raise ValueError("missing registered Game ID 0x0010")
    template = entries[-1]
    if (set(template) != {"id", "name", "status"} | EVIDENCE or type(template["id"]) is not int
            or template["id"] != previous + 1 or template["id"] > 0xFEFF
            or not isinstance(template["name"], str) or not template["name"].strip()
            or any(template[key] not in ("...", "https://...") for key in EVIDENCE)):
        raise ValueError("invalid next-entry template")


def render(data: dict) -> str:
    """Render the policy and game tables from a validated register."""
    lines = [
        "| Range (inclusive) | Purpose | Capacity |", "| --- | --- | ---: |",
    ]
    for row in data["ranges"]:
        first, last = row["first"], row["last"]
        span = f"0x{first:04X}" if first == last else f"0x{first:04X}-0x{last:04X}"
        lines.append(f"| `{span}` | {row['purpose']} | {last - first + 1:,} |")
    lines += ["", "| Game ID | Game | Status | Evidence |", "| --- | --- | --- | --- |"]
    for game in data["games"][:-1]:
        links = " · ".join(f"[{item}]({game[item]})" for item in
                           ("specification", "implementation", "vectors") if item in game)
        evidence = links or "-"
        lines.append(f"| `0x{game['id']:04X}` | {game['name']} | {game['status']} | {evidence} |")
    lines += ["", f"Next entry template: `0x{data['games'][-1]['id']:04X}`."]
    return "\n" + "\n".join(lines) + "\n"


def check(*, root: Path = ROOT, write: bool = False) -> None:
    """Validate the machine register and check or update its Markdown rendering."""
    data = json.loads((root / "game_register.json").read_text(encoding="utf-8"),
                      object_pairs_hook=_unique_object)
    validate(data, root)
    markdown = root / "GAME_REGISTER.md"
    current = markdown.read_text(encoding="utf-8")
    if current.count(BEGIN) != 1 or current.count(END) != 1 or current.index(BEGIN) > current.index(END):
        raise ValueError("missing, repeated or misordered generated table markers")
    prefix = current[:current.index(BEGIN) + len(BEGIN)]
    suffix = current[current.index(END):]
    expected = prefix + render(data) + suffix
    if current != expected:
        if not write:
            raise ValueError("Markdown register differs. Run python -m scripts.validate_register --write")
        markdown.write_text(expected, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update the Markdown tables")
    try:
        check(write=parser.parse_args().write)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print("Game register validated.")


if __name__ == "__main__":
    main()
