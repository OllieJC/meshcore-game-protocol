# GNU C++11 game library

Add `protocol/cpp/include` and `games/tic-tac-toe/cpp/include` to your include path. The library supplies an in-memory player or spectator that validates moves, reconstructs the board, detects wins and draws, handles duplicates and conflicts, and tracks explicit and implicit confirmations.

```cpp
#include <tic_tac_toe.hpp>

int main() {
    using namespace tic_tac_toe;
    Match x(123, Role::x), o(123, Role::o);
    auto setup = x.play();
    if (o.receive(setup) != Result::accepted) return 1;
    x.receive(*o.acknowledge(setup));
    o.receive(x.play(4));
    x.receive(o.play(0));  // This TURN also confirms X's move.
    return x.board() == o.board() ? 0 : 1;
}
```

Use `mcgp::encode` and `mcgp::decode` at the transport boundary and route the frame by channel and Match ID. For signed matches, pass `Match` a verifier that checks the distinct contact key for the expected role, a signing callback and `require_signatures=true`. Set the final constructor argument `send_ack_digest` to include the optional checksum on acknowledgements and reply moves. A spectator supplies verification only. Each match keeps at most ten accepted TURNs. The host chooses when to call `acknowledge()` or `retry()` and supplies its own storage and transport. The [Python client](../python/README.md) provides an example of the recommended timers and persistent delivery tracking.

From the repository root, install the Python peer with `python -m pip install . './games/tic-tac-toe[signing]'`. Run `python -m unittest discover -s games/tic-tac-toe/cpp/tests -v` with a compiler that supports `-std=gnu++11` and OpenSSL development headers available. The suite replays the game vectors, then plays signed matches between a Python player and a compiled C++ player. [Game specification](../README.md) · [Game vectors](../test-vectors.json)
