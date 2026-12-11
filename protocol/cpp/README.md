# MCGP for GNU C++11

Add `protocol/cpp/include` to your target's include path. Compile with `-std=gnu++11` and C++ exceptions enabled. The header-only codec uses the C++ standard library.

```cpp
#include <mcgp/frame.hpp>

int main() {
    mcgp::Frame turn;
    turn.sender = mcgp::Sender{{0x03, 0xa1, 0x07, 0xbf}};  // First four bytes of this radio’s key.
    turn.game_id = 0xff20;
    turn.match_id = 0x5678;
    turn.turn = 1;
    turn.recipient = mcgp::KeyPrefix{{0x29, 0xac, 0xba, 0xe1}};  // Optional.
    turn.body = {0x04};
    auto bytes = mcgp::encode(turn);
    auto received = mcgp::decode(bytes);
    return received.body == turn.body ? 0 : 1;
}
```

Use `mcgp::sender_prefix(public_key)` to copy the first four bytes of a `mcgp::PublicKey` into `frame.sender`. Codec errors throw `std::invalid_argument`. A signed outgoing frame sets `frame.signature = signer(mcgp::signing_bytes(frame))` before encoding. The callback can sign on a companion radio. Use `mcgp::retry(frame, attempt, signer)` to re-sign after changing the attempt. Call `mcgp::ack_for(frame, responder_prefix)` only after game acceptance. Use `mcgp::ack_for(frame, responder_prefix, {}, true)` to include the digest. On a reply TURN, assign `reply.ack_digest = mcgp::payload_digest(previous.body)`. The codec writes the CRC-32/ISO-HDLC value little-endian and includes it in `signing_bytes`. Decoding exposes it as `mcgp::Optional<std::uint32_t>`. Test `if (frame.ack_digest)` for presence, including a zero CRC, and read `*frame.ack_digest` for the value.

For each channel, index matches by `(frame.game_id, *frame.sender, frame.match_id)`. Bind each authorised participant’s sender entry to the same match. This also works for frames with an empty `frame.recipient`.

Decoding checks structure. Select authorised contact keys matching `*frame.sender` and check the signature with the full key before using it. The optional `<mcgp/ed25519.hpp>` adapter provides `mcgp::verify(contact, signing_bytes(frame), *frame.signature)`. It uses OpenSSL's Ed25519 verification and links with `-lcrypto`. A host can supply its own verifier. [OpenSSL Ed25519](https://docs.openssl.org/3.0/man7/EVP_SIGNATURE-ED25519/)

The codec and Tic-tac-toe examples have been cross-compiled with the ESP32-S3 Xtensa GCC 8.4.0 toolchain in GNU C++11 mode. This check produced object files. Firmware linking and on-device operation remain unverified.

Run `python -m unittest discover -s protocol/cpp/tests -v` from the repository root with a compiler that supports `-std=gnu++11` and OpenSSL development headers available. Set `CXX` to select the compiler. If OpenSSL is outside the compiler's search path, set `OPENSSL_PREFIX` to its installation prefix. Python reads the JSON vectors for the test executable.

[Wire specification](../README.md) · [Shared vectors](../test-vectors.json)
