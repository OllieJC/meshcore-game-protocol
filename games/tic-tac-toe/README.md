# Tic-tac-toe (Noughts and Crosses)

Game ID `0x0010` · Registered for MCGP wire version 0 · Two players · Optional passive spectators

The requirement keywords used in this specification follow the [common protocol](../../protocol/README.md).

## Implementations

Both implementations use the same [game vectors](test-vectors.json).

- [Python client](python/README.md) with two-player simulation, interactive play, optional USB radio support, timers and saved matches.
- [GNU C++11 game library](cpp/README.md) for embedding an in-memory player or passive spectator in a host application.

## Setup and roles

Choose a channel and a fresh non-zero 16-bit Match ID. There are two ways to start.

- **Known opponent.** X sends an addressed TURN 0 with an empty body. O accepts the empty board and returns an addressed ACK 0. X waits for this ACK before playing cell 0–8 on TURN 1.
- **Open invitation.** The opener offers to play O by broadcasting an empty TURN 0, attempt zero, without a recipient. Observers MUST stay silent. A volunteer chooses a cell as X and sends an addressed TURN 1 to O. This move also acknowledges the invitation. If included, its digest covers the empty setup body. The opener selects the first eligible valid response, binds X’s sender entry and addresses ACK 1 or its own TURN 2 to X. The reference client sends ACK 1 immediately. Unanswered offers have no delivery timer.

A volunteer treats their first move as provisional until the opener addresses them. If the host observes a validated selection of someone else, call `withdraw_join()` to discard the provisional move and stop retrying. Without evidence of selection, the ordinary retry limit applies. A spectator of a contested offer retains the invitation and candidate moves within local bounds, then replays only the selected X’s move after observing O’s choice. If a prefix collision prevents recognising the selected player, decline the binding and arrange a fresh match. Subsequent TURNs and ACKs in this game MUST carry the other player’s prefix. Other MCGP games may omit recipients throughout play.

Associate X and O with distinct full MeshCore public keys from adverts or shared contacts when arranging a directed match or selecting a volunteer. Each packet MUST carry the prefix of the expected player’s key. Players MAY sign their TURNs and ACKs. A match MAY require both players to sign. Verify a signed packet with the full key assigned to the expected role. If X and O share a four-byte prefix, every accepted packet MUST be signed so the roles can be distinguished. Players and spectators use the same checks. For other unsigned packets, the prefix identifies the claimed role and the match relies on cooperative play.

## TURN and ACK bodies

| Operation | Turn number | Body bytes | Meaning |
| --- | --- | --- | --- |
| TURN | 0 | 0 | Empty board. X for directed setup, O for an open invitation |
| TURN | 1-9 | 1 | Unsigned cell index 0-8. X on odd turns and O on even turns |
| ACK | 0-9 | 0 | Acceptance of the indicated turn and attempt |

A move is 17 bytes and an ACK is 16 bytes before optional trailers. The ACK digest adds four bytes and signing adds 64.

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

Only the intended opponent confirms an addressed TURN. An open invitation accepts a voluntary first move and never solicits automatic ACKs.

For moves 1-8, the opposite player's immediately following legal, accepted move implicitly confirms the preceding move. It is a normal TURN. When ready to play, that player MAY answer a move with their next TURN alone. The reference client allows three minutes from acceptance for this move. Each client can choose its own timing. If the player has yet to move, the device sends a separate ACK automatically. A player MAY acknowledge sooner and play later. Only the other player may send that separate ACK, at most once per received attempt. A signed ACK uses that other player’s key and covers its header and any digest. The opponent MUST send a standalone ACK for a winning or drawing move. If it is lost, acknowledge a new attempt without replaying that move. Spectators MUST remain silent.

An ACK MAY include the common ACK digest (`0x10`). For setup the empty payload gives `00 00 00 00`. For a move, compute CRC-32/ISO-HDLC over the single cell byte. Cell `04` gives `94 2b 6f d5` on the wire. A reply TURN from 2 through 9 MAY include this checksum for the preceding move. TURN 0 MUST omit the digest. TURN 1 MUST omit it after directed setup by X. After an open invitation from O, TURN 1 MAY carry the CRC of the empty setup body. Players and spectators check a digest on a reply move against their own recorded preceding move before updating the board. A mismatch invalidates the whole packet.

For example, X plays turn 1. O plays turn 2, confirming turn 1. X plays turn 3, confirming turn 2. O sends ACK 3 now and plays turn 4 later. [Five datagrams on the wire](../../docs/reliability.md)

## Duplicates, retention and recovery

An identical TURN retransmission has no further effect on the board. An otherwise valid alternative with a different cell, recipient, digest flag or signing choice for an accepted turn is a conflict. Keep the first accepted action and surface the conflict without acknowledging the alternative. A duplicate of a waiting attempt does not restart the three-minute clock. A different attempt of an already accepted move may be acknowledged immediately. Do not apply or acknowledge an out-of-order move before filling the gap. The reference client discards future frames. Loss of an established TURN can be repaired by a retry. Loss of an ACK can be repaired by a retry of the accepted turn or by the next valid move when the implicit rule applies.

Persist the authorised match context, the signing policy and known player keys, TURN 0 and up to nine move records, and any pending delivery and ACK suppression state. Verify and replay the records in order to recover the board. The example USB client uses one local state file per participant. Its saved format is version 6. To play again after using an earlier local wire format, agree a fresh Match ID and use a new state file. The client rejects incompatible saves when loading. By default, send at attempts 0, 1 and 2, six minutes apart. After a further six minutes retain the action and mark its delivery unconfirmed. A later valid ACK or reply still counts. Peers can compare validated records over a separate trusted channel, recover earlier turns, or abandon the old match and agree a fresh ID. Version 0 specifies no wire message to retrieve history or resolve conflicts. A spectator missing a turn cannot reconstruct later states until it obtains the missing record.

A participant controlling a pinned signing key can create conflicting signed actions for its own role. Recipients keep the first valid action and can compare signed histories to identify conflicts. The MeshCore channel controls who can see group traffic. [Security considerations](../../docs/security.md)

## Encoding example

Match ID `0x5678`. X’s public key starts `03 a1 07 bf` and O’s starts `29 ac ba e1`. All bytes below are MCGP frames before MeshCore overhead.

| Action | Frame hex |
| --- | --- |
| directed initialisation (unsigned) | `040003a107bf29acbae1100078560000` |
| initialisation ACK (unsigned) | `0c0029acbae103a107bf100078560000` |
| X plays centre (unsigned) | `040003a107bf29acbae110007856010004` |
| X retries centre (unsigned) | `050003a107bf29acbae110007856010004` |
| O ACKs the retry (unsigned) | `0d0029acbae103a107bf100078560100` |
| O plays top-left and implicitly ACKs centre (unsigned) | `040029acbae103a107bf10007856020000` |
| O ACKs setup with digest (unsigned) | `1c0029acbae103a107bf10007856000000000000` |
| O ACKs centre with digest (unsigned) | `1c0029acbae103a107bf100078560100942b6fd5` |
| O plays top-left and includes the centre digest (unsigned) | `140029acbae103a107bf10007856020000942b6fd5` |
| X ACKs top-left with digest (unsigned) | `1c0003a107bf29acbae11000785602008def02d2` |

To sign the centre move, encode the flags as `24 00` and sign all 17 bytes. The complete frame is

```text
240003a107bf29acbae110007856010004596bf8da47df834c7200bc63778e09a7d872fd2d51b9a81b9896d8a90f6bc04c782fbe3aca8f8de10674d00bc063bc079a35945d9b6d8808e9128cb44d56f907
```

When O replies to cell 4 by playing cell 0, the addressed signed TURN+ACK is 85 bytes. The first 21 bytes are the signing input, followed by O’s 64-byte signature.

```text
34 00          flags: addressed signed TURN with ACK digest, attempt 0
29 ac ba e1    sender O
03 a1 07 bf    recipient X
10 00          Game ID
78 56          Match ID
02 00          turn 2
00             O plays cell 0
94 2b 6f d5    CRC of X’s cell 4
29 99 03 60 06 c2 78 da 1f 6c 47 11 db 5b b4 08
88 b5 a8 c5 0f fb 0f 16 aa cf ad 2c 6f c1 cc 9e
2d ec 12 84 69 10 e8 95 0a db 7c 5f fc eb 54 f8
e0 91 f7 af 3b 03 1c da 07 8e ce 8f 6a 2b 6d 01
```

The [game vectors](test-vectors.json) include directed setup, an open invitation and selection, complete games, retries and a spectator trace.
