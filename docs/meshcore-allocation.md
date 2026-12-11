# Draft MeshCore allocation request

The upstream register permits experimental use of `0xFF00-0xFFFF` and asks projects to demonstrate a working implementation before requesting a permanent group data type. The reviewed table on 11 December 2026 contained no entry covering `0x01A0`. This request is unsubmitted and the number requires upstream approval. See the [source review](meshcore-compatibility.md) and [upstream register](https://github.com/meshcore-dev/MeshCore/blob/main/docs/number_allocations.md).

## Proposed title

Allocate group data type 0x01A0 to MeshCore Game Protocol

## Proposed diff

Insert the row below after `0190` in `docs/number_allocations.md`.

```diff
diff --git a/docs/number_allocations.md b/docs/number_allocations.md
--- a/docs/number_allocations.md
+++ b/docs/number_allocations.md
@@ -26,3 +26,4 @@
 | 0180            | meshseq                     | gurton-thego@proton.me — https://github.com/gurton-thego/meshseq  |
 | 0190            | Meshage                     | meshage@slackspace.net - https://meshage.me                       |
+| 01A0            | MeshCore Game Protocol      | meshcore-game-protocol@olliejc.uk - https://github.com/OllieJC/meshcore-game-protocol |
 | FF00 - FFFF     | -reserved for testing/dev-  |                                                                   |
```

## Proposed description

> MeshCore Game Protocol (MCGP) defines compact datagrams for asynchronous turn-based games over stock MeshCore group data. Please allocate group data type `0x01A0`. A single type covers independently developed games because the MCGP header carries its own Game ID, Match ID, turn number, sender prefix and operation. Game packets can carry Ed25519 signatures with existing MeshCore identities. No game-specific firmware changes are required.
>
> The v0.0.1 alpha includes Tic-tac-toe, a runnable two-player and spectator simulation, and an optional stock USB companion adapter. Automated tests exercise packet loss, duplication, reordering and recovery. The companion adapter has been checked against upstream source and simulated serial responses. Physical radio interoperability is unverified.
>
> [Protocol](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/protocol/README.md) · [Reference implementation](https://github.com/OllieJC/meshcore-game-protocol/tree/v0.0.1/protocol) · [Runnable demonstration](https://github.com/OllieJC/meshcore-game-protocol/tree/v0.0.1/games/tic-tac-toe/python) · [Common vectors](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/protocol/test-vectors.json) · [Game vectors](https://github.com/OllieJC/meshcore-game-protocol/blob/v0.0.1/games/tic-tac-toe/test-vectors.json)

Before filing, make sure the versioned links are public and recheck the live allocation table and open proposals. If physical validation is performed before filing, include the tested firmware, boards and results alongside the simulation evidence. Continue using the development type until the registry change is approved.
