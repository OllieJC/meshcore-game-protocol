# Changelog

## v0.0.1 alpha

- Defines wire version 0 with a 10-byte common header, TURN and ACK, and up to 155 game-specific bytes.
- Supports an optional four-byte little-endian CRC-32/ISO-HDLC ACK digest on standalone ACKs and reply TURNs. Set bit 4 and place it before any signature.
- Allows a game or player to sign a TURN or ACK with their existing MeshCore key. Set bit 5 and append the 64-byte signature.
- Establishes the independent 16-bit Game ID register. Tic-tac-toe uses `0x0010` and is the only registered game.
- Provides independent Python and GNU C++11 codecs and keeps each game’s rules and implementations together. Adds a Tic-tac-toe specification, JSON test vectors, a Python reference, persistent match state, a passive spectator and two radio-free command-line modes.
- Allows three minutes for a reply move before an automatic ACK, with two automatic retries six minutes apart. Adds duplicate and conflict handling, deterministic network simulations and GitHub Actions.
- Adds an optional USB companion example against the stock MeshCore channel data API. Physical radio testing remains outstanding.
- Uses MeshCore's development type `0xFFFF`. The draft request for permanent type `0x01A0` awaits upstream submission and approval.
