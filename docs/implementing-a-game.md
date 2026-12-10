# Implementing a game

MCGP carries small deterministic game actions inside standard MeshCore group datagrams. The [wire specification](protocol.md) supplies the binary envelope and processing rules. Your game supplies the legal actions, match setup and participant rules. Any programming language with byte arrays and unsigned integer operations can implement it.

## Start with the rules

Use a private experimental Game ID in `0xFF00–0xFFFE`, for example `0xFF20`. All test peers must agree on the ID and payload format. On actual MeshCore radios, also agree to use the separate outer type `0xFFFF` on an isolated test channel. The two numbers have different roles.

Fill in the [game specification template](game-specification-template.md). Define how many players may join, who is allowed to initialise, how seats are assigned and which seat can act at each turn. An out-of-band invitation can convey the channel binding, Game ID, fresh random Match ID and roles. For games with multiple active players, agree how to order actions and how to determine which peers must accept them. Explain how each spectator is authorised, joins and reconstructs public state.

Design the smallest deterministic payload that expresses each action. Specify exact byte lengths, ranges, enum values and any game-specific little-endian integers. If a game needs a pass or resignation, define it as an action in the TURN body. Specify the effect of every action on the state and precisely when the match ends. Keep storage and computation bounded for invalid inputs as well as valid ones.

## Encode, validate and apply

Write and read the common header using explicit offsets and little-endian integers. Some languages have no 24-bit integer type. For a turn number `t`, encode the three bytes as `t & 255`, `(t >> 8) & 255` and `(t >> 16) & 255`. Decode as `byte[7] | (byte[8] << 8) | (byte[9] << 16)`, with unsigned bytes. Decode a frame only after checking its length and transport context. Apply the game rules to its body only after checking the wire version, operation and configured match.

A minimal receive loop works as follows:

1. Filter on the channel and outer data type. Decode the frame and find the match by channel binding, Game ID and Match ID.
2. For ACK, verify the game-defined responder and payload and compare the turn and attempt with the pending local action. Update delivery evidence only.
3. For TURN, check the actor and next turn number. A duplicate must have the accepted bytes and ACK policy. A conflict does not overwrite the original action. Invalid or future turns do not advance state.
4. For the next expected TURN, run game validation, commit the new state and store the accepted action. Only after that commit may the designated player send an ACK. A newly committed move may also implicitly confirm the prior action if the game defines that rule.

For a local action, validate and persist it before sending attempt 0. If requesting an ACK, retain the action for retries and keep a separate delivery status. Handle late valid confirmations and cap retries with conservative jittered backoff. For multiple ACK participants, define an ACK body or verified game context that tells the sender which participant has accepted. Anonymous repeat packets alone cannot establish quorum. Passively observing a match must never cause an ACK. [Reliability details](reliability.md)

Persist binding, roles, accepted records, next expected turn and any pending evidence. Allow a client that returns after being offline to process a contiguous prefix again or use the game's recovery procedure. Decide whether to discard or bound future-turn buffering. If necessary, define game-specific resumption or arrange a trusted out-of-band history transfer. Show where a spectator missed part of the history.

## Connect a MeshCore companion

Use stock firmware supporting channel data commands. On transmit, give the radio the configured channel index, outer data type and exactly the MCGP bytes. For example, send the Tic-tac-toe centre move on test channel slot 1:

```text
3e 01 ff ff ff 04 10 00 78 56 34 12 01 00 00 04
|  |  |  |     |
|  |  |  |     MCGP frame
|  |  |  0xffff little-endian outer data type
|  |  Flood marker
|  Channel index
Send Channel Data Datagram command
```

On receive, poll the companion's inbox with `0x0A`. For response `0x1B`, the channel index is byte 4, path metadata is byte 5, outer type is bytes 6–7, data length is byte 8 and the body starts at byte 9. Ignore reserved bytes 2–3. Byte 1 is signed SNR in quarter-decibels. Validate the size and accept only configured channel/type pairs. No path bytes or sender identity follow the path metadata. `PACKET_OK` means local submission. Application acceptance is determined by MCGP. [Verified companion API and USB example](meshcore-compatibility.md)

## Test and register

Run the [common JSON vectors](../tests/vectors.json) in your implementation and publish game-specific vectors modelled on the [Tic-tac-toe vectors](../games/tic-tac-toe/test-vectors.json). Verify both encode and decode, integer boundaries, invalid flags, initialisation, at least one complete match, and a spectator's observed state. Deliberately reorder, duplicate and drop both turns and ACKs. Restart a client between a commit and its retry. Test two clients that share only the written specification and compare their accepted records after each step. Record simulation and physical radio results separately.

Submit your changes through the [Game ID register](../GAME_REGISTER.md). The reference Python codec needs no game-specific changes. A new game uses a separate handler and registers its Game ID with the application's dispatcher.
