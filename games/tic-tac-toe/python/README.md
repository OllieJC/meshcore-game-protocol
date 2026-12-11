# Python client

Install both local packages from the repository root. The game imports the standalone `mcgp` library.

```sh
python -m pip install . ./games/tic-tac-toe
python -m mcgp_tictactoe.demo
python -m mcgp_tictactoe.demo --interactive
```

The scripted match runs two players and a passive spectator. Its virtual clock shows a lost move, a retry after six minutes, a reply TURN and an automatic ACK three minutes later. Interactive mode takes moves from two people sharing a terminal.

For signed play and the game's tests:

```sh
python -m pip install . './games/tic-tac-toe[signing]'
python -m mcgp_tictactoe.demo --sign O --ack-digest
python -m unittest discover -s games/tic-tac-toe/python/tests -v
```

Use `--ack-digest` with either demo mode to add the four-byte CRC-32/ISO-HDLC to replies. The equivalent match option is `send_ack_digest=True`.

For your own interface, create one `mcgp_tictactoe.match.Match` for each selected roster. `Client` routes each authorised sender prefix to its match within the channel and Game ID. Pass the two players’ full 32-byte MeshCore public keys as `x_key` and `o_key`, including when playing without signatures. Add it to a `Client`, pass incoming datagrams to `receive()`, send moves with `play()` and service timers with `poll()`. To offer a game before X is known, call `open_invitation(match_id, o_key, signer)` from `mcgp_tictactoe.match`. Keep the offer. Look up the first eligible volunteer’s full key from their sender prefix, create the match, and call `match.accept_open_reply(offer, move)`. Transmit the returned ACK. On restart, use the persisted match and bindings. Pass a state-file path to retain the board and outstanding deliveries across restarts. [USB radio example](radio.md) · [Game specification](../README.md) · [Game vectors](../test-vectors.json)
