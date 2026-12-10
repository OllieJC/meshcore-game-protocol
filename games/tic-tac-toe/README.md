# Tic-tac-toe (Noughts and Crosses)

Game ID `0x0010` · Registered for MCGP wire version 0 · Two players · Optional passive spectators

The requirement keywords used in this specification follow the [common protocol](../../docs/protocol.md).

## Setup and roles

Participants MUST agree out of band on a MeshCore channel, outer data type, fresh Match ID and the two players' roles X and O. Spectators opt in using the same channel and Match ID. A participant MUST NOT enrol in an unsolicited match. X creates the match and sends TURN 0 with an empty body. TURN 0 establishes an empty board and does not place a mark. Play starts at turn 1. The role belongs to the authorised player in the agreed context. The frame contains no sender field.

## TURN and ACK bodies

| Operation | Turn number | Body bytes | Meaning |
| --- | --- | --- | --- |
| TURN | 0 | 0 | Initialise the empty board. Only X may send |
| TURN | 1–9 | 1 | Unsigned cell index 0–8. X on odd turns and O on even turns |
| ACK | 0–9 | 0 | Acceptance of the corresponding TURN and attempt |

Any other body length, out-of-range byte or turn outside the applicable range is invalid. No leading, trailing or reserved game bytes are defined.

```text
0 | 1 | 2
--+---+--
3 | 4 | 5
--+---+--
6 | 7 | 8
```

A player MUST send only on their own turn. For a move, the match must be initialised, the number must be next, the cell must be empty and the board must be non-terminal. Place the expected player's mark in that cell. Three matching marks in a horizontal row, vertical column or either diagonal win immediately. A full board without a winner is a draw. Check win before draw. Leave the terminal board intact and reject further moves. No pass, resignation, reset or rematch message exists. A rematch uses a fresh Match ID.

When authenticated or otherwise trusted sender metadata is available, a receiver MUST match it to the expected role and reject a different sender. Standard MeshCore group data provides no such metadata. In that context, peers use the turn number and the prearranged role to interpret the datagram. A player MUST reject an otherwise uncommitted incoming TURN in their own role. This game assumes cooperative participants.

## Confirmations

An explicit ACK is optional for each TURN. O is the only acknowledger of TURN 0. On moves, the player who did not make the move is the only acknowledger. That player sends an ACK after accepting an ACK-requested action, with at most one ACK for each received attempt. A recipient MAY suppress ACKs for attempts older than the highest attempt it has already answered. Spectators never answer. Keep the terminal match available for permitted ACKs to its last move.

For moves 1–8, accepting the immediately following legal move by the opposite role implicitly confirms the preceding move. The next move can be sent by a recipient immediately after accepting the previous one, even if its explicit ACK was lost. TURN 0 cannot be implicitly confirmed by X's own first move. If X requested an ACK for TURN 0, X MUST wait for O's valid explicit ACK before moving. X SHOULD request this ACK over unreliable transports. A winning or drawing move has no subsequent implicit confirmation, so its sender SHOULD request an explicit ACK if it needs confirmation.

## Duplicates, retention and recovery

An identical TURN retransmission has no further effect on the board. Different cells or a different ACK request bit for an accepted turn are conflicts. Keep the first accepted action and surface the conflict without acknowledging the alternative. Do not apply or acknowledge an out-of-order move before filling the gap. The reference client discards future frames. Loss of a requested TURN can be repaired by a retry; loss of an ACK can be repaired by a retry of the accepted turn or by the next valid move when the implicit rule applies.

Persist the authorised match context, the TURN 0 record, up to nine accepted move records, and any pending delivery and ACK suppression state. Replay the records in order to recover the board. The example USB client uses one local state file per participant. On retry exhaustion retain the action and mark its status unconfirmed. Peers can compare validated records over a separate trusted channel, recover a missing prefix, or abandon the old match and agree a fresh ID. Version 0 specifies no wire message to retrieve history or resolve conflicts. A spectator missing a turn cannot reconstruct later states until it obtains the missing record.

Anyone with the channel key can impersonate X or O, forge ACKs, replay old frames or induce diverging histories. This specification provides no protection against competitive cheating. Use a private channel with trusted peers. [Security considerations](../../docs/security.md)

## Encoding example

Match ID `0x12345678`. All bytes below are MCGP frames before MeshCore overhead.

| Action | Frame hex |
| --- | --- |
| X initialises and requests an ACK | `04100078563412000000` |
| O ACKs initialisation | `08100078563412000000` |
| X plays centre and requests an ACK | `0410007856341201000004` |
| X retries the centre move | `0510007856341201000004` |
| O ACKs the retry | `09100078563412010000` |
| O plays top-left, implicitly confirming the centre move | `0010007856341202000000` |

Each move is 11 bytes and each ACK is 10 bytes. The [JSON vectors](test-vectors.json) give expected frames, complete win and draw sequences, and a spectator trace. Run `python -m examples.tic_tac_toe` from the repository root for the simulated match.
