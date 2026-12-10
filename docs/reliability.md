# Acknowledgements and retries

Once the opponent has accepted a move, they can play straight away or acknowledge it and think. In Tic-tac-toe this exchange takes five datagrams after setup.

| Sender | Packet on the wire | Effect |
| --- | --- | --- |
| X → O | TURN 1, request set | X plays |
| O → X | TURN 2, request set | O plays and confirms TURN 1 |
| X → O | TURN 3, request set | X plays and confirms TURN 2 |
| O → X | ACK 3 | O confirms TURN 3 while deciding what to play |
| O → X | TURN 4 | O plays later |

TURN 2 and TURN 3 each do the work of a TURN+ACK. An independent client can implement this using just its existing TURN decoder. On accepting a legal move, check whether it is the agreed reply to a pending local action. A separate ACK does not change the board or whose turn comes next. The reference simulator prints this exchange. [Run the example](../README.md#run-the-reference-game)

## If a packet goes missing

Suppose O accepts X's move, sends a separate ACK and the ACK is lost. X can still accept O's legal reply as confirmation. If O has yet to play, X can retry. O recognises the same action and can ACK the new attempt without placing a second mark. In the reference client, pass `defer_ack=True` on receipt when ready to play promptly. Otherwise the client sends a separate ACK. Even when deferring, it answers requested setup, terminal moves and retries explicitly.

The reference waits a random 30-60 seconds after attempt 0, then 60-120, 120-240 and 240-480 seconds after attempts 1, 2 and 3 respectively. It persists the reserved attempt before handing it to the transport. On restart it waits a fresh interval for the highest stored attempt. A failed or uncertain local submission can consume an attempt. Pace concurrent matches and lengthen these windows when conditions warrant.

After the final window, show **unconfirmed**. A missing ACK cannot tell the player whether their move arrived. Retain the action and accept a late valid confirmation. A spectator that missed a turn may need previously recorded turns even when both players received every move. [Normative processing rules](protocol.md)
