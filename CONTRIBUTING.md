# Contributing to MCGP

Small fixes can go straight to a pull request. For changes to the wire protocol or registry policy, open an issue describing the interoperability problem and the impact on existing clients. Keep requirements in the specifications so independent implementations can agree.

Use British English in documentation. Include the old and new byte sequences when changing an encoding. Update the relevant specification, implementation and JSON vectors together, and exercise normal and adverse delivery paths. Record the Python or firmware version, radio model where applicable, and steps to reproduce. Identify simulated and physical testing separately.

Check changes from the repository root on Python 3.10 or later.

```sh
python -m pip install '.[signing]'
python -m unittest discover -s tests -v
python -m scripts.validate_register
python -m examples.tic_tac_toe
```

For new games, start with an experimental Game ID and follow [registration](GAME_REGISTER.md#request-a-permanent-game-id). Maintainers approve permanent allocations by merging registry updates. Contributions are made under the project's [MIT licence](LICENSE).
