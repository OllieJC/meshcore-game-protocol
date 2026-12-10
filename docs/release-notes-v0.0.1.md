# MeshCore Game Protocol v0.0.1 alpha

**Draft GitHub release notes · proposed tag `v0.0.1` · mark as pre-release**

This first alpha defines MCGP wire version 0 for asynchronous turn-based games over stock MeshCore group datagrams. A 10-byte common header carries a Game ID, Match ID, turn number and flags. Endpoints use optional game-level acknowledgement and bounded retries.

Tic-tac-toe is the first registered game (`0x0010`). Its ordinary move fits in 11 bytes before MeshCore overhead. The Python 3.10+ reference includes an interactive terminal game and a simulated two-player match with a passive spectator. The release includes the independent Game ID register, developer guide, game template and machine-readable interoperability vectors.

```sh
python -m examples.tic_tac_toe
python -m examples.tic_tac_toe --interactive
python -m unittest discover -s tests -v
python -m scripts.validate_register
```

The test suite exercises packet loss, duplicate delivery, reordering and state recovery. The optional USB companion example uses verified stock firmware commands and simulated serial exchanges. Physical radio interoperability remains unverified.

Use the development group data type `0xFFFF` for isolated radio testing. Permanent type `0x01A0` remains a proposal. The prior draft has no compatibility requirement. MCGP is available under the MIT licence.

[Protocol](protocol.md) · [Tic-tac-toe](../games/tic-tac-toe/README.md) · [Game register](../GAME_REGISTER.md) · [Changelog](../CHANGELOG.md)
