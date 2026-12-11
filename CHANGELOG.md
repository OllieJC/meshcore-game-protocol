# Changelog

## v0.0.1 alpha

- Introduces wire version 0 for asynchronous games over MeshCore group datagrams. The common header is 12 bytes. It carries 16-bit flags, a four-byte sender prefix and 16-bit Game ID, Match ID and turn number. Bit 2 adds a four-byte recipient. The flags word uses three bits for the wire version and reserves seven for future use.
- Scopes Match IDs to authorised senders within a channel, outer data type and game. Games can omit recipients throughout play. The 165-byte datagram budget leaves 153 bytes for game data with the shortest header, or 81 with a recipient, ACK digest and signature.
- Supports open invitations without an ACK timer. Every established TURN needs confirmation by a designated player. A legal reply TURN can acknowledge the preceding move. Terminal moves require a standalone ACK. Spectators stay silent.
- Recommends three minutes for a reply move and six minutes per transmission, with two automatic retries. The wire supports attempts 0–3. Duplicate delivery and lost acknowledgements leave the accepted game action intact.
- Defines an optional four-byte little-endian CRC-32/ISO-HDLC of the acknowledged TURN’s game body and an optional 64-byte Ed25519 signature using the sender’s MeshCore key. The signature covers the header, game body and any digest.
- Adds independent Python 3.10+ and GNU C++11 codecs, a game register, a developer guide and machine-readable vectors. Tic-tac-toe (`0x0010`) is the first registered game, with Python and C++ clients, simulated multiplayer, interactive play and saved matches in Python.
- Adds GitHub Actions conformance checks and an optional USB companion adapter for stock MeshCore firmware. Physical radio interoperability remains unverified. Outer type `0xFFFF` is for development. Permanent application type `0x01A0` is proposed and awaits upstream approval.
