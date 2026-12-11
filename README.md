# MeshCore Game Protocol

MCGP is an open wire protocol for asynchronous turn-based games over MeshCore. It carries a game action or acknowledgement in one group datagram. Players and spectators keep their own match state. The **v0.0.1 alpha** specifies wire version 0.

## Protocol

```text
[ flags: 2 ][ sender: 4 ][ optional recipient: 4 ][ game ID: 2 ][ match ID: 2 ][ turn: 2 ][ game body ][ optional ACK digest: 4 ][ optional signature: 64 ]
```

The header is **12 bytes**, or **16 bytes** when bit 2 includes a recipient. The sender is the first four bytes of the transmitting player’s MeshCore public key. Within a channel and Game ID, each authorised sender’s prefix and 16-bit Match ID identify the same shared match. Games may omit recipients throughout play. Multi-byte integers use little-endian encoding.

Every established TURN needs confirmation. A game can use the next legal TURN as confirmation or send a standalone ACK. An open invitation can stay unanswered. A reply may carry a four-byte CRC-32/ISO-HDLC of the accepted TURN’s game body (`0x0010`). To sign, set `0x0020`, sign everything through the optional digest with the sender’s MeshCore key, then append the 64-byte Ed25519 signature. [Wire specification](protocol/README.md) · [Test vectors](protocol/test-vectors.json) · [Reliability](docs/reliability.md) · [Security](docs/security.md)

| Implementation | Use |
| --- | --- |
| [Python 3.10+](protocol/python/README.md) | Install with `python -m pip install .`. Includes the codec, simulated transport and a USB companion adapter. |
| [GNU C++11](protocol/cpp/README.md) | Add `protocol/cpp/include` to the include path and include `<mcgp/frame.hpp>`. The codec is header-only. |

MeshCore handles encryption, channel selection and regional routing. MCGP uses the stock group datagram payload (`0x06`). Use outer data type `0xFFFF` for isolated development. Permanent type `0x01A0` remains a proposal. Physical radio interoperability is unverified. [Compatibility review](docs/meshcore-compatibility.md) · [Draft allocation request](docs/meshcore-allocation.md)

## Run the demonstration

From the repository root, install the local packages with Python 3.10 or newer.

```sh
python -m pip install . ./games/tic-tac-toe
python -m mcgp_tictactoe.demo
```

The simulation plays a match with two players and a passive spectator, including a lost move and a retry. Add `--interactive` for two people playing at one terminal.

## Games

Each game under `games/` owns its rules, payloads, vectors, implementations and tests. [Tic-tac-toe](games/tic-tac-toe/README.md) is the first registered game and includes a playable Python demo and a C++ library. To add a game, start with an experimental ID and use the specification template. [Developer guide](docs/implementing-a-game.md) · [Game template](docs/game-specification-template.md) · [Register](GAME_REGISTER.md) · [JSON register](game_register.json)

See the [maintainer checks](CONTRIBUTING.md) to run one implementation's tests or verify the entire checkout. The specification, register, documentation and implementations are available under the [MIT licence](LICENSE).
