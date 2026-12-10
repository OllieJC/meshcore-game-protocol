# MeshCore Game Protocol (MCGP)

MCGP is an open protocol for asynchronous turn-based multiplayer games over MeshCore and low-bandwidth LoRa meshes. Small binary actions conserve airtime. Each client maintains its own match history, so players can play without a server and spectators can follow the game passively.

**v0.0.1 alpha · wire version 0.** The first registered game is Tic-tac-toe (Noughts and Crosses), Game ID `0x0010`. The reference game runs without radios. The optional USB companion adapter was checked against stock firmware source and tested with simulated USB exchanges. Physical radio interoperability remains unverified.

## Protocol at a glance

```text
Offset   0         1           3              7           10
         [ Flags ][ Game ID  ][ Match ID    ][ Turn     ][ Game body ][ Optional signature ]
Bytes       1         2             4             3           variable       0 or 64
```

All multi-byte integers are little-endian. There are two operations, TURN and ACK. A Tic-tac-toe move takes 11 bytes and an ACK takes 10. The next legal move can acknowledge the previous one, so two players can exchange moves without a separate ACK each time.

**To sign a TURN or ACK**, set bit `0x20`, sign the header and body with your existing MeshCore private key, and append the 64-byte signature. The receiver verifies it with your known public key from an advert or shared contact. Each game decides whether signatures are required or players can choose. No handshake is needed.

MCGP uses MeshCore's standard group datagrams (`PAYLOAD_TYPE_GRP_DATA`, `0x06`). Stock compatible firmware handles encryption, channels and regional routing. Development uses the shared MeshCore test type `0xFFFF` on an isolated channel. The project proposes `0x01A0` for permanent use. It requires upstream approval.

## Run the reference game

With Python 3.10 or newer, you can run the game directly from this directory.

```sh
python -m examples.tic_tac_toe
python -m examples.tic_tac_toe --interactive
```

The simulation prints the packets exchanged by two players, including a lost move, a six-minute retry, a reply move and an automatic ACK after three minutes. The virtual clock skips the waits. A passive spectator reconstructs the final board. Interactive mode lets two people play from one terminal.

To exercise optional signatures and run the maintainer checks, install the signing extra. In this example only O signs, so you can compare both reply sizes on the same board.

```sh
python -m pip install '.[signing]'
python -m examples.tic_tac_toe --sign O
python -m unittest discover -s tests -v
python -m scripts.validate_register
```

For a physical radio setup, see the [stock USB companion example](docs/meshcore-compatibility.md#optional-usb-demonstration).

## Implement or register a game

| Resource | Use |
| --- | --- |
| [Wire protocol](docs/protocol.md) | Normative framing, match state and reliability |
| [Developer guide](docs/implementing-a-game.md) and [game specification template](docs/game-specification-template.md) | Design and implement in any language |
| [Game register](GAME_REGISTER.md) and [JSON register](game_register.json) | Find an ID or request registration |
| [Tic-tac-toe wire specification](games/tic-tac-toe/README.md) | Implement the first registered game's rules |
| [Common](tests/vectors.json) and [Tic-tac-toe](games/tic-tac-toe/test-vectors.json) JSON vectors | Check interoperability |
| [Reliability](docs/reliability.md) and [security](docs/security.md) | Design for gaps, retries and shared-channel trust |
| [MeshCore review](docs/meshcore-compatibility.md) and [draft allocation request](docs/meshcore-allocation.md) | Check stock firmware support and allocation status |

Develop new games with an experimental Game ID in `0xFF00-0xFFFE`. Request permanent registration once there is a written specification, a working implementation and test evidence. [Contributing](CONTRIBUTING.md)

The specifications, register, documentation, examples and reference implementation are covered by the [MIT licence](LICENSE), including use in commercial, proprietary and open-source clients.
