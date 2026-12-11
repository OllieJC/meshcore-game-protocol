# Acknowledgements and retries

**Give the other player three minutes to move. Give each transmission six minutes to be confirmed.** These are recommended defaults for games in which the next legal move acknowledges the previous one. Clients can choose different waits or retry counts within the four wire attempt values. They need no agreement on timers. Each device measures the waits on its own clock.

## When you receive a move

If you are the designated responder for an established TURN, start a three-minute timer. If you play before it expires, your TURN also acknowledges that move (TURN+ACK) and you cancel the timer. Otherwise, send one standalone ACK when the timer expires. You can still play later.

A reply carries the responder’s own sender prefix. Either reply can include the four-byte ACK digest of the accepted move. Check a received digest before clearing a pending turn or committing the reply move.

The timer starts when you **accept** the action, even if the first copy you receive is a retry. Another copy of that same attempt does not restart it. If the sender later retries an action you already accepted, you can immediately ACK the new attempt without applying it again. Cancel any outstanding ACK for that action. Spectators stay silent.

A device can ACK sooner if the player chooses. If a reply move is impossible, ACK immediately. This can apply to setup or a terminal action. An open invitation starts no ACK or retry timer. An unaddressed move in an established game follows that game’s roster and confirmation rules.

## When you send a move

| Time without confirmation | Sender action |
| --- | --- |
| 0 minutes | Send the TURN with attempt 0 |
| 6 minutes | Send the same action with attempt 1 |
| 12 minutes | Send the same action with attempt 2. This is the last automatic send |
| 18 minutes | The last response window closes. Mark delivery unconfirmed and stop retrying |

That is **three transmissions in total**. Attempt 3 is valid on the wire for interoperability. The recommended automatic schedule uses attempts 0, 1 and 2. Keep the original sender and optional recipient prefixes on every retry. For signed retries, increment the attempt and sign the updated packet. The six-minute window starts at each actual submission. A busy radio can add a small random delay before a retry. A client waking after a long absence services at most one due send per match and starts the next window from there.

A valid standalone ACK or an accepted reply TURN confirms the pending action immediately and cancels its retry timer. If all three sends go unanswered, the reference UI shows **Undelivered (no acknowledgement)**. This describes the sender's lack of confirmation. The opponent may already have accepted the move. Keep the board and accept a later valid acknowledgement, even after the final timeout.

## Example with one lost TURN

| Time | Packet | What happens |
| --- | --- | --- |
| 0 min | A → B, TURN 1 | A plays. The first transmission is lost |
| 6 min | A → B, TURN 1, attempt 1 | B accepts the move and starts its three-minute timer |
| 8 min | B → A, TURN 2 | B plays two minutes later. That move acknowledges TURN 1. A cancels its retry and starts its three-minute timer for TURN 2 |
| 11 min | A → B, ACK 2 | A is still thinking. Its device acknowledges TURN 2 automatically |
| Later | A → B, TURN 3 | A plays. No additional ACK for TURN 2 is needed |

If the first retry is also lost, the same exchange can happen after the final send at minute 12, with the reply at minute 14 and the automatic ACK at minute 17.

The same rules allow five consecutive datagrams of the form TURN 1 →, ← TURN 2+ACK, TURN 3+ACK →, ← ACK 3, ← TURN 4.

## Timers and recovery

Service local timers while waiting for user input and process incoming confirmations before servicing retries. A small amount of jitter can spread radio traffic. Persist deadlines, reserved attempts and which replies have already been issued. A restart should preserve the attempt count. A locally failed or uncertain submission can consume an attempt. A late retry can recover a lost ACK without changing game state. [Normative processing rules](../protocol/README.md)
