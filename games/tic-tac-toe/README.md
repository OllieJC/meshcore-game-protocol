# Tic-tac-toe (Noughts and Crosses)

Game ID `0x0010` · Registered for MCGP wire version 0 · Two players · Optional passive spectators

The requirement keywords used in this specification follow the [common protocol](../../protocol/README.md).

## Implementations

Both implementations use the same [game vectors](test-vectors.json).

- [Python client](python/README.md) with two-player simulation, interactive play, optional USB radio support, timers and saved matches.
- [GNU C++11 game library](cpp/README.md) for embedding an in-memory player or passive spectator in a host application.

## Setup and roles

Agree on the channel, outer type, fresh Match ID and who plays X and O. X sends TURN 0 with an empty body to initialise the empty board. X also makes the first move. Join a match only by local agreement.

Players MAY sign their TURNs and ACKs. A match MAY require both players to sign. For a signed packet, use the full MeshCore contact key already associated with the expected role. X and O MUST use distinct keys when both sign. Players and spectators use the same verification rules. No key is sent during setup. A match that allows unsigned packets relies on cooperative play for those actions.

## TURN and ACK bodies

| Operation | Turn number | Body bytes | Meaning |
| --- | --- | --- | --- |
| TURN | 0 | 0 | Initialise the empty board. Only X may send |
| TURN | 1-9 | 1 | Unsigned cell index 0-8. X on odd turns and O on even turns |
| ACK | 0-9 | 0 | Acceptance of the indicated turn and attempt |

A move is 11 bytes and an ACK is 10 bytes before optional trailers. The ACK digest adds four bytes and signing adds 64.

Any other body length, out-of-range byte or turn outside the applicable range is invalid. No leading, trailing or reserved game bytes are defined.

```text
0 | 1 | 2
--+---+--
3 | 4 | 5
--+---+--
6 | 7 | 8
```

A player MUST send only on their own turn. For a move, the match must be initialised, the number must be next, the cell must be empty and the board must be non-terminal. Place the expected player's mark in that cell. Three matching marks in a horizontal row, vertical column or either diagonal win immediately. A full board without a winner is a draw. Check win before draw. Leave the terminal board intact and reject further moves. No pass, resignation, reset or rematch message exists. A rematch uses a fresh Match ID.

A player MUST reject an uncommitted incoming TURN for their own role. Verify any signature with the key of the actor for that turn.

## Confirmations

Only O can acknowledge setup. If TURN 0 requests confirmation, X MUST wait for O's separate ACK before playing. X SHOULD request this ACK on an unreliable transport.

For moves 1-8, the opposite player's immediately following legal, accepted move implicitly confirms the preceding move. It is a normal TURN. Its own ACK request bit can be set or clear. When ready to play, that player MAY answer a requested move with their next TURN alone. The reference client allows three minutes from acceptance for this move. Each client can choose its own timing. If the player has yet to move, the device sends a separate ACK automatically. A player MAY acknowledge sooner and play later. Only the other player may send that separate ACK, at most once per received attempt. A signed ACK uses that other player’s key and covers its header and any digest. An explicit ACK is the only confirmation possible for a winning or drawing move. Spectators MUST remain silent.

An ACK MAY include the common ACK digest (`0x10`). For setup the empty payload gives `00 00 00 00`. For a move, compute CRC-32/ISO-HDLC over the single cell byte. Cell `04` gives `94 2b 6f d5` on the wire. A reply TURN from 2 through 9 MAY include this checksum for the preceding move. Both TURN 0 and TURN 1 MUST leave the digest flag clear because X sends both. Players and spectators check a digest on a reply move against their own recorded preceding move before updating the board. A mismatch invalidates the whole packet.

For example, X plays turn 1. O plays turn 2, confirming turn 1. X plays turn 3, confirming turn 2. O sends ACK 3 now and plays turn 4 later. [Five datagrams on the wire](../../docs/reliability.md)

## Duplicates, retention and recovery

An identical TURN retransmission has no further effect on the board. An otherwise valid alternative with a different cell, ACK request bit, digest flag or signing choice for an accepted turn is a conflict. Keep the first accepted action and surface the conflict without acknowledging the alternative. A duplicate of a waiting attempt does not restart the three-minute clock. A different attempt of an already accepted move may be acknowledged immediately. Do not apply or acknowledge an out-of-order move before filling the gap. The reference client discards future frames. Loss of a requested TURN can be repaired by a retry. Loss of an ACK can be repaired by a retry of the accepted turn or by the next valid move when the implicit rule applies.

Persist the authorised match context, the signing policy and known player keys, TURN 0 and up to nine move records, and any pending delivery and ACK suppression state. Verify and replay the records in order to recover the board. The example USB client uses one local state file per participant. By default, send at attempts 0, 1 and 2, six minutes apart. After a further six minutes retain the action and mark its delivery unconfirmed. A later valid ACK or reply still counts. Peers can compare validated records over a separate trusted channel, recover a missing prefix, or abandon the old match and agree a fresh ID. Version 0 specifies no wire message to retrieve history or resolve conflicts. A spectator missing a turn cannot reconstruct later states until it obtains the missing record.

A participant controlling a pinned signing key can create conflicting signed actions for its own role. Recipients keep the first valid action and can compare signed histories to identify conflicts. The MeshCore channel controls who can see group traffic. [Security considerations](../../docs/security.md)

## Encoding example

Match ID `0x12345678`. All bytes below are MCGP frames before MeshCore overhead.

| Action | Frame hex |
| --- | --- |
| initialisation with ACK request (unsigned) | `04100078563412000000` |
| initialisation ACK (unsigned) | `08100078563412000000` |
| X plays centre (unsigned) | `0410007856341201000004` |
| X retries centre (unsigned) | `0510007856341201000004` |
| O ACKs the retry (unsigned) | `09100078563412010000` |
| O plays top-left and implicitly ACKs centre (unsigned) | `0010007856341202000000` |
| O ACKs setup with digest (unsigned) | `1810007856341200000000000000` |
| O ACKs centre with digest (unsigned) | `18100078563412010000942b6fd5` |
| O plays top-left and includes the centre digest (unsigned) | `1410007856341202000000942b6fd5` |
| X ACKs top-left with digest (unsigned) | `181000785634120200008def02d2` |

To sign the centre move, set the first byte to `24` and sign those 11 bytes. The resulting complete frame is

```text
2410007856341201000004d64c1669cac05942e578ac87335388e339ab26b63e7801fc1e4d87a743840b3f7b11b685694dadeca457c08ccfe8be9219bd59632a9f69bc306419e9f4b14f09
```

The [JSON vectors](test-vectors.json) include signed and unsigned frames, test public keys, signing inputs, the five-packet reply sequence, complete games and a spectator receive trace.
