# MCGP Game ID register

This project maintains the 16-bit Game ID namespace independently of the [MeshCore group data-type register](docs/meshcore-allocation.md). One proposed MeshCore application allocation can carry all of the games below.

<!-- BEGIN GENERATED REGISTER -->
| Range (inclusive) | Purpose | Capacity |
| --- | --- | ---: |
| `0x0000-0x000F` | Reserved for future protocol-level use | 16 |
| `0x0010-0x0019` | Initial game allocations | 10 |
| `0x001A-0xFEFF` | Available for permanent game registration | 65,254 |
| `0xFF00-0xFFFE` | Experimental, private and testing use | 255 |
| `0xFFFF` | Reserved | 1 |

| Game ID | Game | Status | Evidence |
| --- | --- | --- | --- |
| `0x0010` | Tic-tac-toe (Noughts and Crosses) | Registered | [specification](games/tic-tac-toe/README.md) · [implementation](mcgp/tic_tac_toe.py) · [vectors](games/tic-tac-toe/test-vectors.json) |
| `0x0011` | Chess | Reserved | - |
| `0x0012` | Draughts (Checkers) | Reserved | - |
| `0x0013` | Connect Four | Reserved | - |
| `0x0014` | Reversi | Reserved | - |
| `0x0015` | Battleships | Reserved | - |
| `0x0016` | Backgammon | Reserved | - |
| `0x0017` | Go | Reserved | - |
| `0x0018` | Mancala | Reserved | - |
| `0x0019` | Nine Men's Morris | Reserved | - |
<!-- END GENERATED REGISTER -->

Only Tic-tac-toe is registered in the v0.0.1 alpha. Reserved entries have no approved wire specification and MUST NOT be used for ordinary game traffic. Retired entries remain assigned to their original format and cannot be reused.

Experimental IDs need no registration. They are reusable by independent developers, are not globally unique and carry no interoperability guarantees. They MUST NOT be treated as permanent allocations. Agree the exact experimental format with peers before exchanging datagrams.

## Request a permanent Game ID

1. Develop with an experimental ID on an isolated channel. Reuse of someone else's private ID is possible.
2. Submit a pull request with an independently implementable specification under `games/<name>/README.md`. Use the [game specification template](docs/game-specification-template.md).
3. Provide a runnable implementation or a durable link to one, instructions to reproduce a full game, and machine-readable encoding and state-transition vectors. Include invalid actions, loss, retries and duplicate handling. Supply evidence showing what was tested in simulation or on hardware.
4. Propose the next available permanent ID in `game_register.json`, or request approval for the corresponding named reservation. Run `python -m scripts.validate_register --write` to regenerate the tables. Maintainers check compatibility with the common protocol, completeness of the specification, reproducibility and collision-free allocation. Registration takes effect when the maintainers merge the allocation.
5. Change clients, examples and vectors from the experimental value to the assigned Game ID together. Retain published behaviour for that ID. Incompatible game changes require a new ID or a versioning mechanism already defined by that game's specification.

A Game ID registration does not grant a MeshCore application allocation. Clients testing over radio still use the MeshCore development namespace until approval. [Developer guide](docs/implementing-a-game.md)
