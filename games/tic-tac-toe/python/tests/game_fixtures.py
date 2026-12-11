"""Deterministic test identities matching the published interoperability vectors."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mcgp.protocol import Frame
from mcgp_tictactoe.match import Match, actor

PRIVATE_KEYS = {
    "X": Ed25519PrivateKey.from_private_bytes(bytes(range(32))),
    "O": Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64))),
}
PUBLIC_KEYS = {role: key.public_key().public_bytes_raw() for role, key in PRIVATE_KEYS.items()}


def seal(frame, role):
    return frame.sign(PRIVATE_KEYS[role].sign)


def turn(game_id, match_id, number, body=b"", **kwargs):
    role = actor(number)
    kwargs.setdefault("recipient", PUBLIC_KEYS["O" if role == "X" else "X"][:4])
    return seal(Frame(game_id, match_id, number, body, sender=PUBLIC_KEYS[role][:4], **kwargs), role)


def make_match(match_id, role, **kwargs):
    signer = PRIVATE_KEYS[role].sign if role in PRIVATE_KEYS else None
    return Match(match_id, role, x_key=PUBLIC_KEYS["X"], o_key=PUBLIC_KEYS["O"],
                 signer=signer, **kwargs)
