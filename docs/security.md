# Security considerations

MCGP version 0's common header has no player identity, signature, timestamp, replay nonce or state commitment. MeshCore handles channel encryption with a shared key. Its channel datagrams carry no individually verified sender, and the short channel MAC cannot establish which participant created a packet. Public channels use a known key. Hashtag channels derive keys from public names. Treat traffic on either as public. On private channels, each key holder can see group data and attempt to impersonate a player. [MeshCore compatibility review](meshcore-compatibility.md)

| Risk | Behaviour and limits |
| --- | --- |
| Impersonation and forged moves | An authorised Match ID and turn prefix are coordination information. A key holder can send a legal-looking move in someone else's slot |
| Malicious ACKs | A forged matching ACK can stop retransmissions before the real receiver has accepted the move |
| Replay | Persist the next turn and accepted records. Fresh random Match IDs and local retention reduce accidental reuse. Replay across state loss or deliberate reuse remains possible |
| Collisions and divergence | Keep an existing history when an alternative action arrives. Two receivers can accept different valid-looking actions first. Compare histories over a trusted channel and start a new match when reconciliation fails |
| Denial of service | Shared airtime, firmware queues and game processing can be exhausted. Discard unsolicited and malformed datagrams before allocating state, cap matches, histories and inputs, and limit retries and replies |
| Hidden information | Every holder of a group key can read group payloads. Private cards, unrevealed moves and secret randomness require game-specific protections |

Cooperative Tic-tac-toe uses agreed local roles and has no anti-cheating mechanism. For competitive games, define how real players bind keys to seats before accepting moves or delivery claims. A game specification can define signatures or per-player authenticated game payloads. Bind proofs to game and wire version, participant, session context, operation, Match ID, turn and action. If attempt is included in a proof, its treatment must permit stable logical-action comparison across retries. Define authenticated ACK evidence separately and account for the bytes and radio airtime.

State commitments can help detect divergence or prove consistency with previously committed information. A bare state hash cannot authenticate a sender. Hidden-information games may require encryption to intended recipients, commitments with unrevealed salts and a fair randomness protocol. Define what spectators can verify without revealing secret state. Future extensions can standardise reusable mechanisms. These mechanisms are outside the common version-zero header.
