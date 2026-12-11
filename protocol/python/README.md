# MCGP for Python

Install from the repository root with `python -m pip install .` (Python 3.10+). The `mcgp` package contains the wire codec, a deterministic simulation and a USB companion adapter. The core has no runtime dependencies.

```python
from mcgp.protocol import Frame, sender_prefix

public_key = bytes.fromhex("03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8")
turn = Frame(game_id=0xFF20, match_id=0x5678, turn=1, sender=sender_prefix(public_key),
             body=b"\x04", recipient=bytes.fromhex("29acbae1"))
assert Frame.decode(turn.encode()) == turn
```

Omit `recipient` for an unaddressed frame. Inside the channel, use `(frame.game_id, frame.sender, frame.match_id)` as the lookup key. Each authorised sender has an entry pointing to the same match. The caller selects the expected participant and game handler. To sign, use `turn.sign(radio.sign)` or another Ed25519 signing callback. To verify a decoded signed frame, use `frame.sender` to select authorised contact keys whose first four bytes match. Check `frame.signature` against `frame.signing_bytes()` with the expected contact's public key before accepting it.

After accepting a TURN, `turn.ack(sender=sender_prefix(responder_key), include_digest=True)` builds a standalone ACK with its four-byte CRC-32/ISO-HDLC. The codec writes the integer little-endian and includes it in the signing input. For a reply TURN, pass `ack_digest=payload_digest(previous.body)` to `Frame`. Import `payload_digest` from `mcgp.protocol`. On receipt, `frame.body` excludes both trailers and `frame.ack_digest is None` means the digest is absent.

`mcgp.transport.Transport` defines the send interface. `mcgp.simulation.Network` can deliver, drop, duplicate or delay datagrams using a virtual clock. To use a USB radio, install `.[companion]`, open a pyserial stream and construct `mcgp.companion.UsbCompanion(stream, channel_index)`. Call `start()` before sending or polling. [MeshCore companion commands](../../docs/meshcore-compatibility.md)

From the repository root:

```sh
python -m pip install '.[test]'
python -m unittest discover -s protocol/python/tests -v
```

[Wire specification](../README.md) · [Shared vectors](../test-vectors.json)
