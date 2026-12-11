# Game name

State the proposed Game ID, supported MCGP wire versions, ruleset revision and registration status. Explain compatibility between versions and link to the implementation and machine-readable test vectors.

## Rules and players

Describe the objective, player count, role names, board or public state representation, and how players and spectators join. Declare any hidden information and what spectators are allowed to see.

## Match initialisation

Define who selects the Match ID, how participants assign roles and bind known public keys to participants, what TURN 0 means, its exact bytes and the resulting initial state. Specify how to recognise an open invitation, how the opener selects a volunteer, which sender entries join the same match, any directed setup acknowledgement and when players can start.

## Game-specific payloads

| Operation | Action | Offset within body | Width | Encoding and valid values |
| --- | --- | ---: | ---: | --- |
| TURN | Initialisation | | | |
| TURN | Action | | | |
| ACK | Acceptance | | | |

Specify exact lengths, byte order, enum meanings, invalid encodings and extension policy. Distinguish authoritative inputs from derived state.

## Turn sequencing and actions

For each state and turn, specify the expected actor, legal moves, validation order and deterministic results. Define who can submit game control actions and how concurrent decisions become a single sequence. Explain conflict and out-of-order handling.

## Acknowledgements

For each established TURN, name the expected responders. Specify when a normal reply TURN confirms the prior action and when a separate ACK is needed. Identify which reply TURNs may carry the common ACK digest of the preceding TURN. Define quorum rules where applicable.

## Completion

List terminal states, tie-breaking rules and who sends the standalone ACK for the final TURN. Explain what state remains accessible after completion and how to start a new match.

## Persistence and recovery

Specify required retained state, how missing or conflicting records are handled, offline rejoining, and how a spectator recovers gaps. Define any state transfer and how to validate its contents.

## Security

State whether signing is required, optional or unused, and how the receiver uses the sender prefix to select authorised full keys. Explain how ambiguous prefixes are handled when signing is optional. Document trust assumptions, bindings between players and actions, authentication of ACKs, replay handling, confidentiality and hidden information requirements. State what a malicious participant can do.

## Examples and test vectors

Give full hexadecimal MCGP frames for initialisation, actions, ACKs, retries and malformed inputs. For signed packets include test public keys, signing inputs and invalid-signature cases. Show a complete game including expected state or history after each action. Link the machine-readable vectors, runnable implementation and test instructions.
