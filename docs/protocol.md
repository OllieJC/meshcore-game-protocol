# MCGP wire protocol version 0

This is the normative common protocol for the MeshCore Game Protocol (MCGP) v0.0.1 alpha. The release version and the two-bit wire version are independent. The individual game specification supplies rules, participants, action encodings and acknowledgement policy.

The requirement keywords MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL have the meanings in BCP 14 when they appear in all capitals. [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) · [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)

## 1. Transport and channel binding

One MCGP frame occupies the data field of one MeshCore group datagram (`PAYLOAD_TYPE_GRP_DATA`, `0x06`). For the decrypted MeshCore transport envelope, the radio supplies:

```text
MeshCore group data    [outer data type: LE16][data length: u8][MCGP frame]
MCGP frame                                                    [10-byte header][game body]
```

The frame MUST be 10–165 bytes long. The game body can occupy at most 155 bytes. Implementations MUST also respect any smaller transport limit, and MUST discard a truncated or oversized frame rather than applying a fragment. Version 0 defines no fragmentation or padding.

The outer group data type `0xFFFF` is permitted for MeshCore development and testing. Use it on an isolated channel agreed by the participants. `0x01A0` is a proposed permanent type and MUST NOT be used as an MCGP allocation until upstream approves it. The outer type is distinct from the [Game ID](../GAME_REGISTER.md), which is inside the frame. Filter by the configured outer type and MeshCore channel before decoding MCGP. The development namespace is shared with other applications, so a syntactically valid frame alone MUST NOT authorise a match.

MeshCore provides shared-key channel encryption and regional routing. MCGP imposes no channel name, region, key or frequency. A local channel binding MUST consistently identify the MeshCore channel configuration and accepted outer data type across reconnects. Local slot numbers can differ between clients or change on one radio. A one-byte channel hash, name, local slot number or region alone is insufficient as a stable identity. Treat configurations sharing an indistinguishable group key as one channel or use different keys. Changes to a binding MUST NOT silently attach old state to another channel or namespace. [MeshCore source review](meshcore-compatibility.md)

## 2. Common header

All integer fields are unsigned. Multi-byte integers MUST use little-endian encoding. Offsets are zero-based, with no alignment bytes or inner length prefix.

| Offset | Bytes | Field | Value |
| ---: | ---: | --- | --- |
| 0 | 1 | Flags | Version, operation, ACK requested, attempt |
| 1 | 2 | Game ID | Game namespace from the [MCGP game register](../GAME_REGISTER.md) |
| 3 | 4 | Match ID | Non-zero random instance identifier |
| 7 | 3 | Turn number | 0 for initialisation, 1–`0xFFFFFF` for subsequent transitions |
| 10 | 0–155 | Game body | Remaining bytes of the datagram, as defined by the game and operation |

```text
Bit         7   6    5   4   3    2    1   0
            version  operation    A    attempt
```

| Bits | Field | Version-zero values |
| --- | --- | --- |
| 7–6 | Version | 0. Values 1–3 are reserved |
| 5–3 | Operation | 0 = TURN, 1 = ACK. Values 2–7 are reserved |
| 2 | ACK requested (A) | Boolean on TURN. MUST be zero on ACK |
| 1–0 | Attempt | 0 = initial send, 1 = first retry, 2 = second retry, 3 = third retry. ACK echoes the received TURN attempt |

`flags = (version << 6) | (operation << 3) | (A << 2) | attempt`.

A TURN with A clear MUST have attempt 0. An ACK body MUST be empty unless the game specification defines a body and its validation rules. A generic codec MAY expose the ACK body opaquely. It is the game's responsibility to accept or discard it.

Receivers MUST discard unsupported versions and operations, malformed frames, Match ID zero and traffic addressed to reserved, unassigned or unsupported Game IDs without replying or changing match state. Game IDs `0x0000–0x000F` and `0xFFFF` MUST NOT be used for game traffic. The nine names reserved in the register have no approved wire behaviour. A codec can decode a structurally valid ID while leaving the registry and installed-game check to dispatch. Experimental IDs require explicit local agreement on the game format.

## 3. Matches and sequencing

The match key is the tuple (local channel binding, Game ID, Match ID). The creator MUST draw a uniformly random non-zero 32-bit Match ID using a secure random source and avoid all locally known IDs for that binding and game, including retained completed matches. Peers MUST NOT replace an existing match on receiving another initialisation. Initialisations with identical encodings can be indistinguishable when IDs collide. If participants detect a collision, they MUST use a fresh ID for the new match and keep the histories separate. A Match ID confers no authority.

TURN 0 MUST initialise a match once. The game specification MUST define the initial state, who can initialise, the exact TURN 0 body and how participants and roles are established. Configuration out of band is valid. A datagram cannot enrol a local player or spectator without the game's authorisation or local opt-in. Games MAY define acknowledgement of initialisation separately from acknowledgement of a move.

After accepting TURN 0, game transitions MUST be numbered contiguously from 1. A valid pass or other control action, if the game defines one, consumes a turn. Receivers MUST apply only the next expected TURN after validating the action and the actor under the game's rules. An ACK MUST NOT consume a turn, apply a move or create a match. Each TURN belongs to exactly one logical action at its number. If a game supports simultaneous decisions, its spec must explain how they become ordered transitions.

A game specification MUST define its terminal conditions. After completion, receivers MUST NOT accept new TURNs for the match. They MAY still identify duplicates, acknowledge previously accepted TURNs and resolve unconfirmed delivery. A match MUST end by `0xFFFFFF`. Turn numbers MUST NOT wrap or be reused. Continuing play requires a fresh Match ID and TURN 0 using whatever continuity rules the game defines. No common invitation, synchronisation, resignation or end operation is defined.

## 4. TURN processing and persistent state

A sender MUST validate and commit its own logical action before submitting it and retain the same frame fields across attempts, except for the attempt bits. A receiver MUST validate the action against its match and commit it before issuing any acknowledgement. Persistent implementations MUST commit durably before sending a TURN or acknowledging acceptance. Maintain enough local state to distinguish accepted duplicates from conflicts after reconnects and restarts.

| Received TURN | Required outcome |
| --- | --- |
| Expected number, valid body, actor and state | Commit once. Apply the game's ACK rules |
| Already committed, same body and ACK policy | Keep state unchanged. A permitted ACK may confirm the received attempt |
| Already committed, different body or ACK policy | Keep the accepted action. Report or record a conflict locally. Do not ACK the conflicting action |
| Higher than expected | Do not commit or ACK. A client MAY discard it or buffer it with strict length, count and lifetime bounds. Revalidate it after filling the gap |
| Unknown match, illegal action or malformed frame | Discard without a reply. A game may allow valid TURN 0 to start a locally authorised match |
| History no longer available for an old TURN | Discard without a reply. Never infer past acceptance from a turn number alone |

The duplicate comparison excludes attempt and lower-layer metadata. For a given match, compare the original game bytes and request bit for that turn. Processing attempt 3 before attempt 0 is valid. Losing or receiving duplicates of any attempt never authorises applying the action again. On detecting conflicting histories, peers SHOULD stop automatic progression and reconcile out of band with the original accepted records, or start a fresh match. Changing the payload on retransmission cannot repair a conflict.

Keep game state, channel binding, role assignments, accepted action records, pending delivery and ACK suppression information for the configured match lifetime. Bound stored matches, future turns and retained history. If a large game retires history, it MUST retain its next expected turn and refuse to ACK turns it can no longer verify. When a match is retired locally, clients SHOULD retain the key or an equivalent tombstone through their retention window and MUST NOT automatically reinstall it from unsolicited traffic. There is no common state transfer or guaranteed catch-up.

## 5. Confirmations and retry attempts

When A is set, an ACK confirms game-level acceptance after validation and commit. Copy the TURN's Game ID, Match ID, turn number and attempt, set operation to ACK, clear A, and encode any game-defined ACK body. Only a participant designated by the game MAY acknowledge. Apply the session's role and identity checks wherever the game has verifiable evidence. Spectators MUST NOT transmit ACKs. ACKs MUST NOT request further ACKs or start their own retry cycle. Games and implementations SHOULD suppress repeated ACKs for the same attempt and keep total replies per TURN bounded.

A sender MUST associate an explicit ACK with a local ACK-requested action and a submitted or possibly submitted attempt of that action. A valid ACK for an earlier attempt can still confirm the action after a retry or final timeout. Ignore ACKs for unknown or unrequested actions, later unsent attempts, invalid bodies and unexpected participants when identifiable. Duplicate ACKs have no effect. Each confirmation applies to the referenced action and game-defined participant only. A multiplayer game MUST define the required responders and how the sender distinguishes them whenever attribution or a quorum matters. Multiple identical ACKs cannot establish a quorum.

A game MAY use a valid, committed subsequent TURN as an implicit acknowledgement. Its rules MUST identify which earlier action and which participant the subsequent TURN confirms. Missing, invalid, uncommitted or duplicate TURNs cannot create new confirmation. Group datagrams contain no verified sender, so context-only acknowledgements are cooperative assertions. Games using verifiable participant bindings MUST ignore evidence from an unexpected participant. [Security considerations](security.md)

A sender MAY retry an ACK-requested TURN while sufficient confirmation is missing. Increment the attempt by one for each retry, with a maximum of three retries. A submission whose outcome is uncertain MAY consume its attempt. Persist attempts conservatively so a restart cannot reset the counter or change a previously sent action. Senders SHOULD use increasing backoff with random jitter and respect radio capacity, queue backpressure and applicable airtime constraints. Changing the attempt usually bypasses MeshCore's content-based duplicate cache, with no guarantee of reception.

After the final response window, the sender MUST stop retransmitting the TURN and report its delivery as **unconfirmed** if the expected evidence is still missing. It MUST retain its accepted local action and MUST NOT infer rejection, roll back, or substitute another action at that turn. A late valid explicit or implicit acknowledgement can still resolve uncertainty for a retained action. [Reliability guidance](reliability.md)

## 6. Spectators

A spectator MAY join an authorised match as a read-only listener and reconstruct the public game state from a contiguous history beginning at TURN 0. Spectators MUST NOT apply a TURN twice, send TURNs on behalf of players or send ACKs. Their presence or absence MUST NOT affect progress or confirmation. Gaps require later receipt of the missing turns or game-defined recovery. Late or incomplete observation does not establish the complete state. Public and hidden information remains governed by the game.

## 7. Binary example

Tic-tac-toe Game ID `0x0010`, Match ID `0x12345678`, turn 1 and centre cell `04`:

```text
04 10 00 78 56 34 12 01 00 00 04   TURN, ACK requested, attempt 0
05 10 00 78 56 34 12 01 00 00 04   TURN retry, attempt 1
09 10 00 78 56 34 12 01 00 00      ACK for attempt 1
```

The [common test vectors](../tests/vectors.json) include malformed frames and integer boundaries. The [Tic-tac-toe vectors](../games/tic-tac-toe/test-vectors.json) include complete games and a spectator receive trace.
