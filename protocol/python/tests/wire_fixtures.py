"""Deterministic test identities matching the published interoperability vectors."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

PRIVATE_KEYS = {
    "A": Ed25519PrivateKey.from_private_bytes(bytes(range(32))),
    "B": Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64))),
}
PUBLIC_KEYS = {role: key.public_key().public_bytes_raw() for role, key in PRIVATE_KEYS.items()}


def seal(frame, role):
    return frame.sign(PRIVATE_KEYS[role].sign)
