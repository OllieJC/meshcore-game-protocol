# USB companion example

Configure a private isolated test channel and compatible MeshCore scope on two stock USB companions. Use a third to observe as a spectator if available. Close other clients attached to these radios. The example drains the inbox, including unrelated text entries, so use a dedicated test setup. Write each participant's state to a separate local path. This script plays a prearranged, addressed match. Pick a fresh non-zero 16-bit Match ID and share it out of band. Take the other player’s full public key (64 hexadecimal digits) from their MeshCore advert or a shared contact. The example reads the local key directly from the radio. A spectator needs the contact keys for both players. Use different channel slot indices if the shared channel occupies different slots.

```sh
python -m pip install . './games/tic-tac-toe[companion]'
python -c 'from mcgp.protocol import new_match_id; print(hex(new_match_id()))'
```

Add `--ack-digest` on a player’s device to include a checksum in its replies. These commands require both players to sign. To make signing optional, omit `--require-signatures` and pass `--sign` only on radios that should sign. For unsigned play, omit both signing switches and keep the contact keys so the client can match each sender prefix to its role. Replace the placeholders with the contact keys and use the agreed Match ID, USB ports and slots. Start O and the optional spectator before X. Each player follows a short scripted cell preference list. The default scripts give X a win.

```sh
x_key='<X radio public key in hex>'
o_key='<O radio public key in hex>'
python -m mcgp_tictactoe.radio /dev/cu.O O 0x5678 --channel-index 2 --require-signatures --x-key "$x_key" --state o.mcgp-state.json
python -m mcgp_tictactoe.radio /dev/cu.S S 0x5678 --channel-index 3 --require-signatures --x-key "$x_key" --o-key "$o_key" --state s.mcgp-state.json
python -m mcgp_tictactoe.radio /dev/cu.X X 0x5678 --channel-index 1 --require-signatures --o-key "$o_key" --state x.mcgp-state.json
```

Leave clients running while delivery is pending and exit with Ctrl+C. Restart with the same role, Match ID, channel key, participant keys and state file to resume. Serial timeouts require reconnecting because a delayed USB response cannot be safely attributed to a new command. The example handles USB. Library-based, BLE and other bindings must implement their own companion host transport and have not been exercised here.
