# MeshCore Game Protocol

MCGP is an open wire protocol for asynchronous turn-based games over MeshCore. It carries a game action or acknowledgement in one group datagram. Players and spectators keep their own match state. The **v0.0.1 alpha** specifies wire version 0.

## Protocol

```text
[ flags: 2 ][ sender: 4 ][ optional recipient: 4 ][ game ID: 2 ][ match ID: 2 ][ turn: 2 ][ game body ][ optional ACK digest: 4 ][ optional signature: 64 ]
```

The common header is 12 bytes, or 16 when bit 2 includes a recipient. Match lookup uses the sender prefix and 16-bit Match ID within a channel and game. Recipient-less games can omit the recipient throughout play. Every TURN and ACK carries the first four bytes of its sender’s MeshCore public key in key order. Receivers use this prefix to look up a contact. Multi-byte integers are little-endian. TURN carries a game-defined action. Every established TURN needs confirmation, and a game can let a subsequent TURN acknowledge the previous one. Set `0x10` to include CRC-32/ISO-HDLC of the acknowledged TURN’s game payload, encoded in four little-endian bytes. To sign, set `0x20`, sign the header, game body and any digest with the sender's MeshCore key, then append the 64-byte signature. [Wire specification](protocol/README.md) · [Test vectors](protocol/test-vectors.json) · [Reliability](docs/reliability.md) · [Security](docs/security.md)

| Implementation | Use |
| --- | --- |
| [Python 3.10+](protocol/python/README.md) | Install with `python -m pip install .`. Includes the codec, simulated transport and a USB companion adapter. |
| [GNU C++11](protocol/cpp/README.md) | Add `protocol/cpp/include` to the include path and include `<mcgp/frame.hpp>`. The codec is header-only. |

MeshCore handles encryption, channel selection and regional routing. MCGP uses the stock group datagram payload (`0x06`). Use outer data type `0xFFFF` for isolated development. Permanent type `0x01A0` remains a proposal. Physical radio interoperability is unverified. [Compatibility review](docs/meshcore-compatibility.md) · [Draft allocation request](docs/meshcore-allocation.md)

## Games

Each game under `games/` owns its rules, payloads, vectors, implementations and tests. [Tic-tac-toe](games/tic-tac-toe/README.md) is the first registered game and includes a playable Python demo and a C++ library. To add a game, start with an experimental ID and use the specification template. [Developer guide](docs/implementing-a-game.md) · [Game template](docs/game-specification-template.md) · [Register](GAME_REGISTER.md) · [JSON register](game_register.json)

See the [maintainer checks](CONTRIBUTING.md) to run one implementation's tests or verify the entire checkout. The specification, register, documentation and implementations are available under the [MIT licence](LICENSE).
