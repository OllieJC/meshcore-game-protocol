# Security considerations

A verified signature tells you that the holder of a particular MeshCore private key signed the displayed header and body. Use the full public key from the expected player's advert or shared contact. Confirm the association with the person if identity matters. A display name or short key prefix is insufficient. A connected host with access to the radio's signing commands can act for that radio.

A game that allows unsigned play also allows a channel member to impersonate a player, forge an ACK or remove a signature and present the packet as unsigned. Label replies accordingly. For authenticated matches, require signatures on every TURN and ACK, including setup and any move counted as a confirmation. Discard marked packets that cannot be verified. [Wire rules](../protocol/README.md#3-optional-signatures)

A signature covers only the MCGP header and game body. A signed ACK identifies a match, turn and attempt. It contains no digest of the accepted move. Persist the first accepted action and reject conflicts. A dishonest player can give different peers incompatible signed moves. Another channel can carry a copy of the same signed packet. Filter by local channel and outer type, retain accepted turns, and choose a fresh Match ID for every game. Reusing an identical match context can make an old packet valid again.

MeshCore uses shared-key channel encryption. Anyone with the channel key can read the board and game payloads. Treat public and hashtag channels as public. For games with hidden information, specify how private moves stay secret and when they can be revealed. Competitive games may need game-specific state commitments, authenticated history or a dispute procedure. [MeshCore compatibility review](meshcore-compatibility.md)

Peers can fill queues, consume airtime or withhold moves and confirmations. Filter unconfigured matches and invalid lengths early. Bound active matches, stored turns, retries and replies. A signature provides no guarantee of delivery or fair play.
