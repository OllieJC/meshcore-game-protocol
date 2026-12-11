# MeshCore Game Protocol v0.0.1 alpha

**Draft GitHub release notes · proposed tag `v0.0.1` · mark as pre-release**

This first alpha defines MCGP wire version 0 for asynchronous turn-based games over stock MeshCore group datagrams. A 14-byte common header carries flags, the first four bytes of the sender’s MeshCore public key, Game ID, Match ID and turn number. Receivers use the sender prefix to find the full contact key for verification. Games can sign a TURN or ACK with the player's existing MeshCore key by setting bit 5 and appending a 64-byte Ed25519 signature. A legal next move can confirm the previous move. Either form of acknowledgement can include a four-byte little-endian CRC-32/ISO-HDLC of the accepted game payload (`0x10`). The signature covers the digest when both are present. By default the device automatically acknowledges after three minutes of thinking time. Unconfirmed sends get two retries six minutes apart.

Tic-tac-toe is the first registered game (`0x0010`). Its ordinary move fits in 15 bytes, or 79 when signed before MeshCore overhead. The Python 3.10+ reference includes an interactive terminal game and a simulated two-player match with a passive spectator. The release includes the independent Game ID register, developer guide, game template and machine-readable interoperability vectors.

The common codec is available in Python and GNU C++11. Game implementations, examples and vectors live with their individual game specification. The register links one reference implementation per game. [Component tests and verification commands](../CONTRIBUTING.md#maintainer-checks)

The test suite exercises packet loss, duplicate delivery, reordering and state recovery. The optional USB companion example uses verified stock firmware commands and simulated serial exchanges. Physical radio interoperability remains unverified.

Use the development group data type `0xFFFF` for isolated radio testing. Permanent type `0x01A0` remains a proposal. MCGP is available under the MIT licence.

[Protocol](../protocol/README.md) · [Tic-tac-toe](../games/tic-tac-toe/README.md) · [Game register](../GAME_REGISTER.md) · [Changelog](../CHANGELOG.md)
