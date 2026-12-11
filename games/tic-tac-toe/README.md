# Tic-tac-toe (Noughts and Crosses)

Game ID `0x0010` · Registered for MCGP wire version 0 · Two players · Optional passive spectators

The requirement keywords used in this specification follow the [common protocol](../../protocol/README.md).

## Implementations

Both implementations use the same [game vectors](test-vectors.json).

- [Python client](python/README.md) with two-player simulation, interactive play, optional USB radio support, timers and saved matches.
- [GNU C++11 game library](cpp/README.md) for embedding an in-memory player or passive spectator in a host application.

## Setup and roles

Agree on the channel, outer type, fresh Match ID and who plays X and O. X sends TURN 0 with an empty body to initialise the empty board. X also makes the first move. Join a match only by local agreement.

Associate X and O with distinct full MeshCore public keys from adverts or shared contacts before setup. Each packet MUST carry the prefix of the expected player’s key. Players MAY sign their TURNs and ACKs. A match MAY require both players to sign. Verify a signed packet with the full key assigned to the expected role. If X and O share a four-byte prefix, every accepted packet MUST be signed so the roles can be distinguished. Players and spectators use the same checks. For other unsigned packets, the prefix identifies the claimed role and the match relies on cooperative play.

## TURN and ACK bodies

| Operation | Turn number | Body bytes | Meaning |
| --- | --- | --- | --- |
| TURN | 0 | 0 | Initialise the empty board. Only X may send |
| TURN | 1-9 | 1 | Unsigned cell index 0-8. X on odd turns and O on even turns |
| ACK | 0-9 | 0 | Acceptance of the indicated turn and attempt |

A move is 15 bytes and an ACK is 14 bytes before optional trailers. The ACK digest adds four bytes and signing adds 64.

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

Persist the authorised match context, the signing policy and known player keys, TURN 0 and up to nine move records, and any pending delivery and ACK suppression state. Verify and replay the records in order to recover the board. The example USB client uses one local state file per participant. Its saved format is version 5. To play again after using an earlier local draft with the 10-byte header, agree a fresh Match ID and use a new state file. The client rejects incompatible saves when loading. By default, send at attempts 0, 1 and 2, six minutes apart. After a further six minutes retain the action and mark its delivery unconfirmed. A later valid ACK or reply still counts. Peers can compare validated records over a separate trusted channel, recover earlier turns, or abandon the old match and agree a fresh ID. Version 0 specifies no wire message to retrieve history or resolve conflicts. A spectator missing a turn cannot reconstruct later states until it obtains the missing record.

A participant controlling a pinned signing key can create conflicting signed actions for its own role. Recipients keep the first valid action and can compare signed histories to identify conflicts. The MeshCore channel controls who can see group traffic. [Security considerations](../../docs/security.md)

## Encoding example

Match ID `0x12345678`. X’s public key starts `03 a1 07 bf` and O’s starts `29 ac ba e1`. All bytes below are MCGP frames before MeshCore overhead.

| Action | Frame hex |
| --- | --- |
| initialisation with ACK request (unsigned) | `0403a107bf100078563412000000` |
| initialisation ACK (unsigned) | `0829acbae1100078563412000000` |
| X plays centre (unsigned) | `0403a107bf10007856341201000004` |
| X retries centre (unsigned) | `0503a107bf10007856341201000004` |
| O ACKs the retry (unsigned) | `0929acbae1100078563412010000` |
| O plays top-left and implicitly ACKs centre (unsigned) | `0029acbae110007856341202000000` |
| O ACKs setup with digest (unsigned) | `1829acbae110007856341200000000000000` |
| O ACKs centre with digest (unsigned) | `1829acbae1100078563412010000942b6fd5` |
| O plays top-left and includes the centre digest (unsigned) | `1429acbae110007856341202000000942b6fd5` |
| X ACKs top-left with digest (unsigned) | `1803a107bf1000785634120200008def02d2` |

To sign the centre move, set the first byte to `24` and sign those 15 bytes. The resulting complete frame is

```text
2403a107bf100078563412010000043d496c33d108ff0789842d357c25547bb149f3bc81b3c9a584295a155f4f6f2e7c5369b64723ddf06790e254efd61d86a227ca3f5ad4f36cd1b709dc1242b60b
```

When O replies to cell 4 by playing cell 0, the signed TURN+ACK with digest is 83 bytes. The first 19 bytes are the signing input. The last 64 are O’s signature.

```text
34             flags: signed TURN, includes ACK digest, requests an ACK, attempt 0
29 ac ba e1    sender: O’s public-key prefix
10 00          Game ID 0x0010
78 56 34 12    Match ID 0x12345678
02 00 00       turn 2
00             O plays cell 0
94 2b 6f d5    CRC-32/ISO-HDLC of X’s cell byte 04
08 a1 df c9 4c 6b b4 90 63 42 90 5d 74 95 2b 97
00 e3 79 8f 34 e5 a2 29 b2 a9 23 97 1f 3e d1 af
c5 12 db 43 39 f0 50 5d 4f f9 c4 24 9e e7 39 bc
c1 af d7 dd 1a 67 a5 50 0f f7 5f c7 ba 4e e6 02
```

The [JSON vectors](test-vectors.json) include signed and unsigned frames, test public keys, signing inputs, the five-packet reply sequence, complete games and a spectator receive trace.
