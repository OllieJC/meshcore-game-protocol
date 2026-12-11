# MeshCore Game Protocol v0.0.1 alpha

**Draft GitHub release notes · tag `v0.0.1` · mark as pre-release**

MCGP wire version 0 carries turn-based game moves and acknowledgements over stock MeshCore group datagrams. Python 3.10+ and GNU C++11 implementations share the published wire vectors.

- **Framing.** The 12-byte header carries 16-bit flags, a four-byte sender prefix and 16-bit game, match and turn fields. A four-byte recipient extends it to 16 bytes. An authorised sender’s prefix and Match ID identify the match within a channel, outer data type and game. Games may omit recipients throughout play.
- **Confirmation.** An open invitation stays silent until a volunteer joins. Every established TURN requires confirmation. A legal reply move can acknowledge the preceding TURN. A winning or drawing move gets a standalone ACK. For games with a reply window, the recommended defaults are three minutes before an automatic ACK and six minutes per transmission, with two automatic retries.
- **Integrity and identity.** Replies can include a four-byte little-endian CRC-32/ISO-HDLC of the accepted game body. A player can use their existing MeshCore key to sign the header, game body and any digest. Verification uses the full contact key.
- **First game.** Tic-tac-toe (`0x0010`) includes an interactive Python demo, a radio-free two-player simulation with a passive spectator and a GNU C++11 game library. An addressed move occupies 17 bytes, 81 with a signature, or 85 with both signature and digest, before MeshCore transport overhead.

The alpha uses development group data type `0xFFFF`. Permanent type `0x01A0` is proposed. The optional USB companion integration has been checked against stock firmware source and simulated serial exchanges. Physical radio interoperability remains unverified.

[Wire specification](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/protocol/README.md) · [Game register](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/GAME_REGISTER.md) · [Tic-tac-toe demo](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/games/tic-tac-toe/python/README.md) · [Verification commands](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/CONTRIBUTING.md#maintainer-checks) · [Changelog](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/CHANGELOG.md) · [MIT licence](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/LICENSE)
