# MeshCore Game Protocol (MCGP)

MCGP is an open protocol for asynchronous turn-based multiplayer games over MeshCore and low-bandwidth LoRa meshes. Small binary actions conserve airtime. Each client maintains its own match history, so players can play without a server and spectators can follow the game passively.

**v0.0.1 alpha · wire version 0.** The first registered game is Tic-tac-toe (Noughts and Crosses), Game ID `0x0010`. The reference game runs without radios. The optional USB companion adapter was checked against stock firmware source and tested with simulated USB exchanges. Physical radio interoperability remains unverified.

## Protocol at a glance

```text
Offset   0         1           3              7           10
         [ Flags ][ Game ID  ][ Match ID    ][ Turn     ][ Game body … ]
Bytes       1         2             4             3           0–155
```

All multi-byte integers are little-endian. Version 0 defines `TURN` and optional `ACK`. A Tic-tac-toe move uses 11 bytes before MeshCore overhead. An ACK confirms an accepted action and can use just the 10-byte header. Retries preserve the action and duplicate delivery never applies it twice.

MCGP uses MeshCore's standard group datagrams (`PAYLOAD_TYPE_GRP_DATA`, `0x06`). Stock compatible firmware handles encryption, channels and regional routing. Development uses the shared MeshCore test type `0xFFFF` on an isolated channel. The project proposes `0x01A0` for permanent use. It requires upstream approval.

## Run the reference game

Use Python 3.10 or newer from the repository root. The simulations use only the standard library.

```sh
python -m examples.tic_tac_toe
python -m examples.tic_tac_toe --interactive
python -m unittest discover -s tests -v
python -m scripts.validate_register
```

The scripted simulation exercises a lost ACK, a retry, duplicate delivery and implicit acknowledgement before both players and a passive spectator agree on the result. Interactive mode lets two players enter moves from one terminal. See the [stock USB companion example](docs/meshcore-compatibility.md#optional-usb-demonstration) for an optional radio setup.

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

Develop new games with an experimental Game ID in `0xFF00–0xFFFE`. Request permanent registration once there is a written specification, a working implementation and test evidence. [Contributing](CONTRIBUTING.md)

The specifications, register, documentation, examples and reference implementation are covered by the [MIT licence](LICENSE), including use in commercial, proprietary and open-source clients.
