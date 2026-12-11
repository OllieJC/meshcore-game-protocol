# Implementing a game

MCGP sends a small game action over a MeshCore channel. MeshCore delivers datagrams. Your game decides whether a move is legal, who can play it and what confirms it. You can implement a game in any language. [Wire specification](../protocol/README.md)

## Define the game

1. Pick an experimental Game ID in `0xFF00-0xFFFE`. Share it and your draft rules with your test peers. The MeshCore outer type for development is a separate number, `0xFFFF`.
2. Specify TURN 0, the player roles, how to identify the actor of each TURN or ACK and when the game ends. Use the smallest body that completely describes each action. Document lengths, byte order, valid values and state transitions.
3. Decide whether to require signatures, offer them to players or leave them unused. A shared channel permits reading the traffic. Only verification against the expected player's known key establishes who signed a reply.
4. Decide what counts as acceptance. In alternating games the next legal move can confirm the previous one. For multiplayer games, name the required responders and explain how a receiver distinguishes them. For spectators, define how to observe public state starting from setup. [Game specification template](game-specification-template.md)

Use the opening sender’s prefix to distinguish matches with equal IDs. Add each authorised participant’s sender prefix to the lookup table for that match. Reject overlapping entries. A game may leave recipients absent, including in multiplayer play. Specify who confirms each accepted action. For an open invitation, stay silent until a person volunteers with the game-defined reply TURN. Match that first addressed reply to the saved offer, validate it, then bind the volunteer’s sender. Later lookup works even if the game omits recipients.

## Send one packet

Choose a fresh non-zero random 16-bit Match ID unused by this sender and agree the channel, game and roles with the other players. Encode the 12-byte header (16 with a recipient), then your game body. For every TURN or ACK, copy the first four bytes of your MeshCore public key directly after flags, in their original order. The turn number occupies two little-endian bytes. TURN 0 sets up the match and TURN 1 is the first action.

Here a player sends action byte `04` in an experimental game (`0xFF20`) addressed to the contact whose key starts `29 ac ba e1`.

```text
04 00 | 03 a1 07 bf | 29 ac ba e1 | 20 ff | 78 56 | 01 00 | 04
flags | sender      | recipient   | game  | match | turn  | action
```

**To include an ACK digest**, set `0x10` and compute CRC-32/ISO-HDLC over the accepted TURN’s game body. The single action byte `04` above gives `0xD56F2B94`. Append `94 2b 6f d5` after your own game body. On a standalone ACK it refers to the numbered TURN. On a reply TURN it refers to the preceding TURN.

**To sign any TURN or ACK**, set bit 5 (`0x0020`), sign everything assembled so far (including any digest), then append the 64-byte Ed25519 result. In this example that changes the first byte from `04` to `24`. The player's existing MeshCore private key can stay on the radio. For verification, use the public key from the expected player's advert or a shared contact. No handshake is needed.

## Receive a reply

- Check the frame length, flags, channel, game and match. Use the sender prefix to look up candidate contacts, then use the game rules to determine which full keys are authorised. With the signing bit set, accept only if exactly one such key verifies the last 64 bytes against all preceding bytes. An unsigned prefix can be copied by anyone. Reject a missing required signature, an invalid signature or an unknown signer. A UI can show **verified signature** or **unsigned** on accepted replies.
- If `0x10` is set, read the four bytes immediately before the signature (or at the end of the packet when unsigned) as a little-endian integer. Compare it with CRC-32/ISO-HDLC of the referenced TURN’s game body. Discard the entire reply on a mismatch.
- For a TURN, check the sequence and validate the action against the current state. Commit it once. The immediately following legal opponent move can confirm your pending move when the game specifies that rule.
- If you are a designated responder and your next move can acknowledge this established TURN, start a three-minute timer. Sending your move cancels the timer. If it expires, automatically send a separate ACK with the same game, match, turn and attempt. Use your own sender prefix and address it to the author when the game uses recipients. Confirm a terminal move with a standalone ACK. A spectator always stays silent.
- For an ACK, check its responder, body and reference to a pending local attempt. Update delivery status. The board and turn order stay the same. [Example of a five-packet exchange](reliability.md)

## Recover after loss

Persist accepted actions, the match context, pending attempts and which attempts you acknowledged. Replaying a duplicate must never apply a move twice. Discard an out-of-order move or buffer a bounded number until the gap is filled. Preserve the first valid action if a different action arrives for an occupied turn. A returning player or spectator needs the missing valid records before resuming.

If confirmation is missing, allow six minutes per send. Preserve the action and any digest, increment the attempt and re-sign the packet when signing. The default sends twice more, at six and twelve minutes. Cancel retries as soon as a valid ACK or reply TURN arrives. After a final six-minute wait, report unconfirmed delivery and continue to accept late evidence. [Reliability](reliability.md)

## Connect a companion

Use stock group datagrams. A USB flood send on test channel slot 1 has command body `3e 01 ff ff ff` followed by the complete MCGP frame. To sign, give the header, game body and any digest to the stock radio signing commands before submission. Poll the inbox and validate the channel slot, outer type and data length before passing an incoming frame to the game. The radio's queue response concerns local submission. Game acceptance comes from a valid reply. [Companion command details](meshcore-compatibility.md)

## Test and register

Check exact frame bytes, correct and incorrect signatures, both kinds of confirmation, full matches and spectator silence. Simulate dropped moves, lost ACKs, retries, duplicates, reordering and restarting halfway through play. Compare two independent clients' accepted histories. Document hardware results separately from simulations. [Common vectors](../protocol/test-vectors.json)

Request a permanent ID with your game specification, implementation, test vectors and compatibility statement. A new game only needs a game handler and dispatcher entry. Keep the game specification and its shared test vectors together. Place each language implementation and its tests in a sibling directory. Link the reference implementation in the register and any alternatives from the game specification. [Registration process](../GAME_REGISTER.md#request-a-permanent-game-id)
