# MCGP wire protocol version 0

This is the normative common specification for MCGP v0.0.1 alpha. Release numbers and wire versions are independent. The words MUST, MUST NOT, SHOULD, SHOULD NOT and MAY have their BCP 14 meanings when capitalised. [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) · [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)

## 1. Transport

Send one MCGP frame in the data field of a standard MeshCore group datagram (`PAYLOAD_TYPE_GRP_DATA`, `0x06`). The decrypted envelope is `[outer type LE16][data length u8][MCGP frame]`. MeshCore handles channel encryption, routing and regional scope. Participants choose their channel and scope. For development use outer type `0xFFFF` on an agreed test channel. `0x01A0` is a proposed permanent type and requires upstream approval. [MeshCore source review](../docs/meshcore-compatibility.md)

Filter by configured channel and outer type, then look up the Game ID, sender prefix and Match ID as specified in §4. Persist a stable local identity for the channel configuration and outer type. Local slot numbers, channel names, short hashes and regions alone are insufficient. Treat channels sharing indistinguishable keys as one channel. A channel or key change MUST NOT silently attach another channel's state.

## 2. Common header

All multi-byte integers are unsigned and little-endian. Copy key prefixes in their original byte order. Each TURN or ACK fits in one MeshCore group datagram, up to 165 bytes or a smaller local transport limit.

| Field | Bytes | Offset without recipient | Offset with recipient |
| --- | ---: | ---: | ---: |
| Flags | 2 | 0 | 0 |
| Sender key prefix | 4 | 2 | 2 |
| Recipient key prefix, if bit 2 is set | 4 | absent | 6 |
| Game ID | 2 | 6 | 10 |
| Match ID (non-zero) | 2 | 8 | 12 |
| Turn number | 2 | 10 | 14 |
| Game body | variable | 12 | 16 |

Every packet MUST carry the first four bytes of the transmitting participant’s MeshCore public key as its sender. When present, the recipient is the first four bytes of the intended participant’s public key. All-zero prefixes are valid. A game MAY omit the recipient throughout play. The game defines when addressing is meaningful. All channel members, including spectators, can still receive an addressed datagram.

### Flags

The binary column shows the numeric 16-bit word, most significant bit first. Transmit its low byte first.

| Bits | Field | Binary mask | Hex mask | Meaning |
| --- | --- | --- | --- | --- |
| 15–13 | Wire version | `1110 0000 0000 0000` | `0xE000` | Three bits, zero for this alpha |
| 12–6 | Reserved | `0001 1111 1100 0000` | `0x1FC0` | Seven bits for future allocation. Send zero and discard frames with any set in version 0 |
| 5 | Signature | `0000 0000 0010 0000` | `0x0020` | Append a 64-byte Ed25519 signature |
| 4 | ACK digest | `0000 0000 0001 0000` | `0x0010` | Append a four-byte little-endian CRC-32/ISO-HDLC after the game body |
| 3 | Operation | `0000 0000 0000 1000` | `0x0008` | 0 = TURN, 1 = standalone ACK |
| 2 | Recipient present | `0000 0000 0000 0100` | `0x0004` | Insert four recipient bytes immediately after sender |
| 1–0 | Attempt | `0000 0000 0000 0011` | `0x0003` | 0 = initial transmission, 1–3 = retries. A standalone ACK echoes the TURN attempt |

For example, `34 00` encodes a signed, addressed TURN with an ACK digest on attempt zero. The same TURN without a recipient uses `30 00`. The game body ends where the flagged trailers begin. The signature always comes last. Receivers MUST reject a packet shorter than its indicated header and trailers. An ACK has an empty body unless the game defines one.

| Trailers | Minimum frame, no recipient / with recipient | Maximum game body, no recipient / with recipient |
| --- | ---: | ---: |
| None | 12 / 16 | 153 / 149 |
| Digest | 16 / 20 | 149 / 145 |
| Signature | 76 / 80 | 89 / 85 |
| Digest, signature | 80 / 84 | 85 / 81 |

Discard unsupported versions or operations, malformed or oversized frames, unknown or unauthorised matches, and traffic for unsupported, reserved or unassigned games. Do not reply or change state. Game IDs `0x0000-0x000F` and `0xFFFF` MUST NOT carry game traffic. Experimental game formats require prior agreement. A generic codec can expose a structurally valid ID and leave dispatch to the game registry. [Game register](../GAME_REGISTER.md)

## 3. Optional signatures

Each game defines when a player may sign or when a signature is required. The same rule encodes a signed TURN and a signed ACK.

1. Set `0x20` in the flags word and encode the header, game body and ACK digest if present.
2. Sign those exact bytes with the sender's existing MeshCore private key using ordinary Ed25519.
3. Append the raw 64-byte signature. That is the complete packet.

Use `sender` to look up known full MeshCore public keys from adverts or shared contacts. Restrict candidates to keys authorised by the game for this action or acknowledgement. If `0x20` is set, verify the final 64 bytes against **all preceding bytes of this frame**, including both flag bytes, the sender and any recipient. Accept the claimed signer only if exactly one distinct authorised full key with that prefix verifies. Two contacts can share a prefix. Selecting the first matching contact can misattribute a packet. No handshake is needed. A retry changes the flags word, so sign the updated frame. [Ed25519](https://www.rfc-editor.org/rfc/rfc8032#section-5.1)

If the match requires signatures, discard a frame with the signature bit clear. If the bit is set and the key is unavailable or verification fails, the receiver MUST NOT apply the action, acknowledge it or use it to confirm delivery. Show a reply as signed only after successful verification. Under a policy that accepts unsigned packets, an unsigned reply provides no proof of who sent it.

## 4. Starting and ending a match

Within a channel and outer data type, look up incoming frames by **(Game ID, sender prefix, Match ID)**. TURN 0 establishes the opener’s entry. As authorised players join, bind each player’s own sender entry to the same match and history. Games with prearranged rosters can install these entries at setup. Persist the opener and participant bindings with the match. A recipient is optional and MUST NOT be required for lookup.

For example, A opens match `0x5678`. An authorised move from B with that number uses B’s sender entry and advances A’s match. C can independently open `0x5678` in the same game if its participants’ entries are disjoint. If B is already using that ID in another retained match, the new binding is ambiguous: keep the existing binding and use a fresh ID for the new game. Never merge histories or choose a match based on the first prefix collision. A four-byte prefix is a lookup hint. Apply the full sender and authorisation checks in §3.

Choose a uniformly random non-zero 16-bit Match ID outside the opener’s active and retained IDs for that channel and game. The creator MUST avoid reuse within this scope. A participant MUST decline a binding that would overlap an existing sender entry. Use a fresh ID if the scope is ambiguous. A repeated setup MUST NOT reset a match.

**Open invitations.** A game can define a recipient-less TURN 0 as an offer for an opponent. Nobody owes an ACK or starts a retry timer for an unanswered offer. A volunteer joins deliberately by sending the game’s first legal TURN+ACK to the opener. To handle a previously unbound sender, correlate the addressed joining TURN with the saved offer using the opener’s prefix, channel, game and Match ID. Validate eligibility, signature policy and action before installing the sender entry. A two-player opener selects one valid volunteer, binds their sender and addresses its next ACK or TURN to them. A standalone ACK cannot claim an open place. The game defines how competing volunteers and spectators recognise the selection. An established recipient-less game identifies its responders from the roster and game rules. Omitting the recipient on an established TURN does not reopen the game.

After TURN 0, number actions contiguously from 1. Exactly one logical action occupies each number. The game defines valid actions, expected actors, how concurrent decisions are ordered and when play ends. A pass consumes a turn if the game defines it. An ACK never consumes a turn. Reject new actions once the game ends, but allow confirmations and duplicates of previously accepted actions. End the match by `0xFFFF`. The counter MUST NOT wrap. Further play requires a fresh match.

## 5. Receiving a TURN

Validate the header, match, actor, signature policy and game body. A sender MUST commit its own legal action before sending it. A receiver MUST commit a valid action before confirming it.

| Received turn | Receiver action |
| --- | --- |
| Next expected and legal | Commit once and apply the game's confirmation rule |
| Already accepted, same logical action | Leave the game state alone. A designated participant may ACK this attempt |
| Already accepted, conflicting action | Keep the first accepted action, surface the conflict locally and do not ACK the alternative |
| Future turn | Do not commit or ACK. Discard or keep a bounded buffer and revalidate after filling the gap |
| Illegal action or old turn with no retained record | Discard without replying |

For a given match and turn, a retry MUST preserve its sender prefix, recipient (including absence), game body, actor, signing choice and any ACK digest (presence and value). Compare those fields after validation. Attempt number and signature bytes can change across transmissions. A retry can arrive before the original. On conflict, peers SHOULD pause and compare their accepted histories out of band or start a fresh match.

Keep role assignments, signing policy and known player keys with match state, accepted actions, pending delivery and which attempts were answered. Persistent clients MUST save acceptance before transmitting a move or a confirmation and preserve retry limits across restarts. Bound stored history, pending frames and active matches. A client that expires history MUST remember its next turn and discard duplicates it can no longer check. Retiring a match SHOULD prevent unsolicited traffic from reopening it.

## 6. Acknowledging an accepted turn

Every established TURN requires confirmation from the responder or responders designated by the game, including its final TURN. Open invitations are the exception. A player can confirm in either of two ways.

- **Reply with a TURN.** If the game defines the next legal move as evidence of accepting the previous move, send it normally. The recipient MUST validate and commit it before counting the confirmation. “TURN+ACK” describes what that one TURN does. The game rules give the TURN this meaning even when the digest flag is clear. Its own action also needs confirmation.
- **Reply with an ACK.** After accepting the action, copy its Game ID, Match ID, turn number and attempt. Write your own sender prefix. Set the operation to ACK. If addressing the reply, use the original author’s prefix as its recipient. Apply the game's signing policy to this ACK independently. A player can send the ACK and play later. The game or client chooses how long to wait for a reply move before sending a separate ACK.

Games MUST specify which subsequent move confirms which action, when a separate ACK is needed and which participant each reply represents. Multiplayer games MUST define how to recognise each required responder. One reply cannot prove acceptance by every player. An invalid, unexpected, future or duplicate move cannot supply new implicit confirmation. Spectators MUST NOT reply. An ACK MUST NOT trigger another ACK. When no subsequent legal TURN can confirm the action, each designated responder MUST send a standalone ACK.

Use an explicit ACK only for a local pending action and an attempt that might already have been sent. Ignore unknown, duplicate, late-for-another-turn or unexpected ACKs. A delayed valid ACK for an earlier attempt of the same pending action still counts. Responders SHOULD send at most one separate ACK per received attempt.

### Optional ACK digest

A responder MAY set bit 4 (`0x10`) to say which payload it accepted. Compute CRC-32/ISO-HDLC over the **accepted TURN’s game body bytes**. Exclude its header, digest and signature, so the value stays the same on a retry. Write the result as four little-endian bytes immediately after the reply’s game body. If bit 5 (`0x20`) is also set, the signature MUST cover the header, the reply’s game body and all four digest bytes, in that order. Append the 64-byte signature last.

CRC parameters are width 32, polynomial `0x04C11DB7`, initial value `0xFFFFFFFF`, reflected input and output, and final XOR `0xFFFFFFFF`. The empty body gives `00 00 00 00`. The nine ASCII bytes of `123456789` give `0xCBF43926`, encoded as `26 39 F4 CB`. [CRC-32/ISO-HDLC parameters](https://reveng.sourceforge.io/crc-catalogue/17plus.htm#crc.cat.crc-32-iso-hdlc)

- For a standalone ACK numbered *n*, use the body of TURN *n*.
- For a reply TURN numbered *n*, use the body of TURN *n − 1*. The game MUST permit this player’s move to acknowledge that preceding TURN. TURN 0 MUST have the digest flag clear.

Before accepting a flagged reply, the receiver MUST compare its digest with the locally recorded TURN body in the same match. A missing reference, mismatched digest or unauthorised acknowledgement MUST leave game state and delivery status untouched and MUST NOT trigger an ACK. An out-of-order TURN can be revalidated once the missing history arrives. A matching digest still requires the usual actor, game and signature checks. Including a digest is optional for either form of confirmation.

## 7. Retrying and observing

If confirmation for an established TURN is missing, a sender MAY retry the same logical TURN. Increment the attempt for each retry and re-sign the updated packet when signed. The two-bit field represents attempts 0 through 3. It MUST NOT wrap for the same action. Receivers MUST handle all four encodings, regardless of how many retries they send themselves. Stop automatic retries once the required confirmation arrives. On exhausting the local retry policy, keep the action and report delivery as unconfirmed. A later valid ACK or reply TURN can still confirm it.

**Recommended client defaults.** Allow three minutes for a reply move before sending a separate ACK. Allow six minutes per transmission and use at most two automatic retries (three sends total). The wire defines no timer, negotiation or required automatic retry count. A client MAY acknowledge sooner, wait longer, use fewer attempts or use attempt 3. Receivers MUST NOT reject an otherwise valid packet because its timing differs from their own policy. [Reliability examples](../docs/reliability.md)

Spectators follow the same validation and sequencing rules, beginning at TURN 0. They MUST NOT transmit moves or ACKs. A spectator needs a contiguous history from TURN 0 before displaying a complete state. Recovery or private information is game-specific. [Security considerations](../docs/security.md)

## 8. Binary example

In this recipient-less experimental game (`0xFF00`), the roster designates B to confirm A’s turn. Both peers use Match ID `0x5678`. B’s ACK echoes attempt 2 and carries two game-defined bytes.

```text
02 00 | 03 a1 07 bf | 00 ff | 78 56 | 03 02 | 06       TURN 515, attempt 2
0a 00 | 29 ac ba e1 | 00 ff | 78 56 | 03 02 | 03 c0    ACK 515, attempt 2
```

Here B addresses a reply to A. The CRC of TURN 7’s body `ff 02` is `a1 8e f3 3c` in wire order.

```text
1c 00 | 29 ac ba e1 | 03 a1 07 bf | 00 ff | 78 56 | 07 00 | 03 c0 | a1 8e f3 3c   ACK 7
14 00 | 29 ac ba e1 | 03 a1 07 bf | 00 ff | 78 56 | 08 00 | aa bb | a1 8e f3 3c   TURN 8 confirming TURN 7
```

To sign either reply, set bit 5, sign all bytes through the digest and append the 64-byte result. [Wire vectors](test-vectors.json) · [Python implementation](python/README.md) · [C++ implementation](cpp/README.md)
