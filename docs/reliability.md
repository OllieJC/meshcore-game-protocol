# Reliability and airtime

A local send result tells the application whether its radio or transport accepted a submission. A game ACK is evidence that the expected participant accepted the game action. Keep these events distinct in the application display and state.

The reference polls timers on a monotonic clock. It reserves and persists an attempt before handing bytes to the transport. After attempt 0 it waits a uniformly random 30–60 seconds, then 60–120 seconds after attempt 1 and 120–240 seconds after attempt 2. After attempt 3 it waits 240–480 seconds before marking the result unconfirmed. On restart it waits a fresh full interval for the highest stored attempt. It conservatively consumes an attempt on local submission failure as well, with no rapid queue retry. A radio timeout can leave the submission outcome unknown. Keep one outstanding ACK-requested local action per Tic-tac-toe match.

```text
X                              O
TURN 1 (attempt 0) ----------> validate and commit
                 x <---------- ACK (lost)
        random backoff
TURN 1 (attempt 1) ----------> recognise duplicate
ACK received     <------------ ACK (attempt 1)
```

If O sends its valid next move first, that move can confirm X's previous move under the game's implicit rule. If no evidence arrives, the local action still stands. Deliveries can remain uncertain even if both boards agree. With initialisation acknowledged, Tic-tac-toe normally moves in lockstep. Receiving a future turn leaves the next expected turn unchanged. A spectator can still miss a prefix when both players receive it and consequently have no reason to retransmit.

Use expected ACK participants and bound retransmissions on each match. The reference sends ACKs only from the non-acting player, once per increasing attempt. Group traffic has shared airtime costs, so a busy client should also pace submissions across matches and defer for router or radio congestion. Use a longer window when several minutes of offline time or a long mesh path is normal. Keep the exact logical TURN for retries regardless of radio reconnects or path changes.

Use persistent state to distinguish a replay, a conflicting action and a fresh transition. The reference writes a bounded snapshot through a temporary file and atomic replacement before returning outbound bytes. Use one process per state file and keep its channel binding and role consistent on restart. Durability after sudden power loss depends on the filesystem. A failure after storing state but before the radio receives an ACK can lose that ACK. A subsequent TURN attempt can still be acknowledged without reapplying the action. [Normative processing rules](protocol.md)
