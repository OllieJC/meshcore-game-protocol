# Contributing to MCGP

Small fixes can go straight to a pull request. For changes to the wire protocol or registry policy, open an issue describing the interoperability problem and the impact on existing clients. Keep normative requirements in the specifications. Use British English in documentation.

Put common wire changes in `protocol/`. Put each game's specification, JSON vectors and language-specific implementations and tests under `games/<name>/`. Provide a reference implementation link for registration. Independent implementations in any language are welcome. [Registration process](GAME_REGISTER.md#request-a-permanent-game-id)

## Maintainer checks

Run these commands from the repository root. The protocol checks run independently of the games.

```sh
python -m pip install '.[test]'
python -m unittest discover -s protocol/python/tests -v
python -m unittest discover -s protocol/cpp/tests -v
python -m scripts.validate_register
python -m unittest discover -s tests -v
```

For the game and cross-language checks:

```sh
python -m pip install . './games/tic-tac-toe[signing]'
python -m unittest discover -s games/tic-tac-toe/python/tests -v
python -m unittest discover -s games/tic-tac-toe/cpp/tests -v
python -m mcgp_tictactoe.demo --sign O
```

The C++ tests use the system C++ compiler in GNU C++11 mode (`-std=gnu++11`) and OpenSSL development headers. Set `OPENSSL_PREFIX` when needed, for example to the path reported by `brew --prefix openssl` on macOS. Only the optional crypto adapter and its tests need OpenSSL. Python 3.10+ reads the shared JSON vectors.

For a wire change, update the specification, implementations and vectors together. Include the old and new byte sequences. For transport changes, record simulated and physical results separately, including any firmware and radio models tested. Contributions use the project's [MIT licence](LICENSE).
