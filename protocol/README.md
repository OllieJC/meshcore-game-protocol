# MCGP wire protocol version 0

This is the normative common specification for MCGP v0.0.1 alpha. Release numbers and wire versions are independent. The words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY have their BCP 14 meanings when capitalised. [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) · [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)

## 1. Transport

Send one MCGP frame in the data field of a standard MeshCore group datagram (`PAYLOAD_TYPE_GRP_DATA`, `0x06`). The decrypted envelope is `[outer type LE16][data length u8][MCGP frame]`. MeshCore handles channel encryption, routing and regional scope. Participants choose their channel and scope. For development use outer type `0xFFFF` on an agreed test channel. `0x01A0` is a proposed permanent type and requires upstream approval. [MeshCore source review](../docs/meshcore-compatibility.md)

Filter by configured channel and outer type, then by Game ID and Match ID. Persist a stable local identity for the channel configuration and outer type. Local slot numbers, channel names, short hashes and regions alone are insufficient. Treat channels sharing indistinguishable keys as one channel. A channel or key change MUST NOT silently attach another channel's state.

## 2. Common header

All integers are unsigned and multi-byte integers use little-endian encoding. The common header is 14 bytes. One complete frame is 14–165 bytes. Respect any smaller transport limit. Send a complete frame in one datagram, without fragmentation, padding or an inner length field.

| Offset | Bytes | Field |
| ---: | ---: | --- |
| 0 | 1 | Flags |
| 1 | 4 | Sender, first four bytes of the transmitting participant’s MeshCore public key |
| 5 | 2 | Game ID |
| 7 | 4 | Match ID, non-zero |
| 11 | 3 | Turn number |
| 14 | variable | Game body, defined by the game and operation |
| 14 + body length | 4 | Little-endian CRC-32/ISO-HDLC ACK digest, present only when bit 4 is set |
| End minus 64 | 64 | Ed25519 signature, present only when bit 5 is set |

Every TURN and ACK MUST carry the transmitting participant’s `sender`. Copy bytes 0 through 3 of the 32-byte MeshCore public key verbatim, including any leading zero bytes. For a key starting `03 a1 07 bf`, write `03 a1 07 bf`. An ACK or reply TURN carries the responder’s own prefix. All players in a match share the match key defined in §4.

### Flags byte

Read the binary masks from bit 7 on the left to bit 0 on the right. A `1` in a mask marks a bit belonging to that field.

| Bits | Field | Binary mask | Hex mask | Encoded values |
| --- | --- | --- | --- | --- |
| 7–6 | Wire version | `1100 0000` | `0xC0` | MUST be `00` for wire version 0 |
| 5 | Signature | `0010 0000` | `0x20` | `0` = absent, `1` = final 64 bytes are the signature |
| 4 | ACK digest | `0001 0000` | `0x10` | `0` = absent, `1` = four digest bytes follow the game body, before any signature |
| 3 | Operation | `0000 1000` | `0x08` | `0` = TURN, `1` = standalone ACK |
| 2 | ACK requested | `0000 0100` | `0x04` | `0` = no request, `1` = request confirmation of this TURN. MUST be `0` on ACK |
| 1–0 | Attempt | `0000 0011` | `0x03` | `00` = initial send, `01` = first retry, `10` = second retry, `11` = third retry. An ACK echoes the received attempt |

For example, `0011 0100` (`0x34`) is a signed TURN on its first transmission. Bit 4 includes a digest of the preceding TURN that this move acknowledges. Bit 2 asks the other player to acknowledge the new move.

A TURN with the request bit clear MUST have attempt zero. An ACK has an empty body unless the game defines one. The game body takes the bytes between the header and the flagged trailers. Both flags are independent. Receivers MUST reject frames too short for their flags.

| Trailers in wire order | Minimum frame | Maximum game body |
| --- | ---: | ---: |
| None | 14 | 151 |
| Digest | 18 | 147 |
| Signature | 78 | 87 |
| Digest, signature | 82 | 83 |

Discard unsupported versions or operations, malformed or oversized frames, unknown or unauthorised matches, and traffic for unsupported, reserved or unassigned games. Do not reply or change state. Game IDs `0x0000-0x000F` and `0xFFFF` MUST NOT carry game traffic. Experimental game formats require prior agreement. A generic codec can expose a structurally valid ID and leave dispatch to the game registry. [Game register](../GAME_REGISTER.md)

## 3. Optional signatures

Each game defines when a player may sign or when a signature is required. The same rule encodes a signed TURN and a signed ACK.

1. Set `0x20` in the flags byte and encode the header, game body and ACK digest if present.
2. Sign those exact bytes with the sender's existing MeshCore private key using ordinary Ed25519.
3. Append the raw 64-byte signature. That is the complete packet.

Use `sender` to look up known full MeshCore public keys from adverts or shared contacts. Restrict candidates to keys authorised by the game for this action or acknowledgement. If `0x20` is set, verify the final 64 bytes against **all preceding bytes of this frame**, including the four sender bytes. Accept the claimed signer only if exactly one distinct authorised full key with that prefix verifies. Two contacts can share a prefix. Selecting the first matching contact can misattribute a packet. No handshake is needed. A retry changes the flags byte, so sign the updated frame. [Ed25519](https://www.rfc-editor.org/rfc/rfc8032#section-5.1)

If the match requires signatures, discard a frame with the signature bit clear. If the bit is set and the key is unavailable or verification fails, the receiver MUST NOT apply the action, acknowledge it or use it to confirm delivery. Show a reply as signed only after successful verification. Under a policy that accepts unsigned packets, an unsigned reply provides no proof of who sent it.

## 4. Starting and ending a match

The match key is (channel and outer type, Game ID, Match ID). The creator MUST choose a uniformly random non-zero 32-bit Match ID using a secure random source and avoid IDs already known in that context, including retained completed matches. TURN 0 initialises the game once. The game defines the setup body, authorisation, participants, role assignment and initial state. Participants can arrange these outside MCGP. Receiving a datagram MUST NOT enrol a player or spectator without authorisation.

On an ID collision, keep the existing history and start the new match with a fresh ID. Identical initialisations can be indistinguishable. Use fresh IDs even when the same players move between channels.

After TURN 0, number actions contiguously from 1. Exactly one logical action occupies each number. The game defines valid actions, expected actors, how concurrent decisions are ordered and when play ends. A pass consumes a turn if the game defines it. An ACK never consumes a turn. Reject new actions once the game ends, but allow confirmations and duplicates of previously accepted actions. End the match by `0xFFFFFF`. The counter MUST NOT wrap. Further play requires a fresh match.

## 5. Receiving a TURN

Validate the header, match, actor, signature policy and game body. A sender MUST commit its own legal action before sending it. A receiver MUST commit a valid action before confirming it.

| Received turn | Receiver action |
| --- | --- |
| Next expected and legal | Commit once and apply the game's confirmation rule |
| Already accepted, same logical action | Leave the game state alone. A designated participant may ACK this attempt |
| Already accepted, conflicting action | Keep the first accepted action, surface the conflict locally and do not ACK the alternative |
| Future turn | Do not commit or ACK. Discard or keep a bounded buffer and revalidate after filling the gap |
| Illegal action or old turn with no retained record | Discard without replying |

For a given match and turn, a retry MUST preserve its sender prefix, game body, actor, signing choice, ACK request and any ACK digest (presence and value). Compare those fields after validation. Attempt number and signature bytes can change across transmissions. A retry can arrive before the original. On conflict, peers SHOULD pause and compare their accepted histories out of band or start a fresh match.

Keep role assignments, signing policy and known player keys with match state, accepted actions, pending delivery and which attempts were answered. Persistent clients MUST save acceptance before transmitting a move or a confirmation and preserve retry limits across restarts. Bound stored history, pending frames and active matches. A client that expires history MUST remember its next turn and discard duplicates it can no longer check. Retiring a match SHOULD prevent unsolicited traffic from reopening it.

## 6. Acknowledging an accepted turn

When a TURN requests confirmation, the game designates who can answer. A player can confirm in either of two ways.

- **Reply with a TURN.** If the game defines the next legal move as evidence of accepting the previous move, send it normally. The recipient MUST validate and commit it before counting the confirmation. “TURN+ACK” describes what that one TURN does. The game rules give the TURN this meaning even when the digest flag is clear. Its request bit asks for confirmation of its own action.
- **Reply with an ACK.** After accepting the action, copy its Game ID, Match ID, turn number and attempt. Write your own sender prefix. Set operation to ACK and clear the request bit. Apply the game's signing policy to this ACK independently. A player can send the ACK and play later. The game or client chooses how long to wait for a reply move before sending a separate ACK.

Games MUST specify which subsequent move confirms which action, when a separate ACK is needed and which participant each reply represents. Multiplayer games MUST define how to recognise each required responder. One reply cannot prove acceptance by every player. An invalid, unexpected, future or duplicate move cannot supply new implicit confirmation. Spectators MUST NOT reply. An ACK MUST NOT request or trigger another ACK.

Use an explicit ACK only for a local pending action that requested confirmation and an attempt that might already have been sent. Ignore unknown, duplicate, late-for-another-turn or unexpected ACKs. A delayed valid ACK for an earlier attempt of the same pending action still counts. Responders SHOULD send at most one separate ACK per received attempt.

### Optional ACK digest

A responder MAY set bit 4 (`0x10`) to say which payload it accepted. Compute CRC-32/ISO-HDLC over the **accepted TURN’s game body bytes**. Exclude its header, digest and signature, so the value stays the same on a retry. Write the result as four little-endian bytes immediately after the reply’s game body. If bit 5 (`0x20`) is also set, the signature MUST cover the header, the reply’s game body and all four digest bytes, in that order. Append the 64-byte signature last.

CRC parameters are width 32, polynomial `0x04C11DB7`, initial value `0xFFFFFFFF`, reflected input and output, and final XOR `0xFFFFFFFF`. The empty body gives `00 00 00 00`. The nine ASCII bytes of `123456789` give `0xCBF43926`, encoded as `26 39 F4 CB`. [CRC-32/ISO-HDLC parameters](https://reveng.sourceforge.io/crc-catalogue/17plus.htm#crc.cat.crc-32-iso-hdlc)

- For a standalone ACK numbered *n*, use the body of TURN *n*.
- For a reply TURN numbered *n*, use the body of TURN *n − 1*. The game MUST permit this player’s move to acknowledge that preceding TURN. TURN 0 MUST have the digest flag clear.

Before accepting a flagged reply, the receiver MUST compare its digest with the locally recorded TURN body in the same match. A missing reference, mismatched digest or unauthorised acknowledgement MUST leave game state and delivery status untouched and MUST NOT trigger an ACK. An out-of-order TURN can be revalidated once the missing history arrives. A matching digest still requires the usual actor, game and signature checks. The digest flag reports acceptance and the request bit asks for confirmation of the outgoing move. Either can be set independently on a reply TURN.

## 7. Retrying and observing

If confirmation is missing, a sender MAY retry the same logical TURN. Increment the attempt for each retry and re-sign the updated packet when signed. The two-bit field represents attempts 0 through 3. It MUST NOT wrap for the same action. Receivers MUST handle all four encodings, regardless of how many retries they send themselves. Stop automatic retries once the required confirmation arrives. On exhausting the local retry policy, keep the action and report delivery as unconfirmed. A later valid ACK or reply TURN can still confirm it.

**Recommended client defaults.** Allow three minutes for a reply move before sending a separate ACK. Allow six minutes per transmission and use at most two automatic retries (three sends total). The wire defines no timer, negotiation or required automatic retry count. A client MAY acknowledge sooner, wait longer, use fewer attempts or use attempt 3. Receivers MUST NOT reject an otherwise valid packet because its timing differs from their own policy. [Reliability examples](../docs/reliability.md)

Spectators follow the same validation and sequencing rules, beginning at TURN 0. They MUST NOT transmit moves or ACKs. A spectator needs a contiguous history from TURN 0 before displaying a complete state. Recovery or private information is game-specific. [Security considerations](../docs/security.md)

## 8. Binary example

For an experimental Game ID of `0xFF00`, the following TURN carries one opaque byte and requests confirmation. Its retry attempt is 2. The example ACK echoes that attempt and carries a two-byte game-defined body.

```text
06 03 a1 07 bf 00 ff 78 56 34 12 03 02 01 06      TURN, body 06
0a 29 ac ba e1 00 ff 78 56 34 12 03 02 01 03 c0   ACK, body 03 c0
```

For example, if the accepted TURN’s game body was `ff 02`, its CRC is `0x3CF38EA1`. These two replies to TURN 7 show how to split the game body from the digest.

```text
18 29 ac ba e1 00 ff 78 56 34 12 07 00 00 | 03 c0 | a1 8e f3 3c   ACK 7 with a game-defined body
14 29 ac ba e1 00 ff 78 56 34 12 08 00 00 | aa bb | a1 8e f3 3c   TURN 8 acknowledges TURN 7 and requests an ACK
```

To sign either reply, set bit 5, sign the bytes through the digest and append the 64-byte result. [Wire vectors](test-vectors.json) · [Python implementation](python/README.md) · [C++ implementation](cpp/README.md)
