"""Play locally or run a scripted two-player game with a passive spectator."""

import argparse
from functools import partial
from random import Random

from mcgp.protocol import Frame, Operation, new_match_id
from mcgp.simulation import Network
from mcgp.tic_tac_toe import Client, Match, actor, other
from mcgp.transport import Datagram


def setup(network: Network, match_id: int, *, sign: tuple[str, ...] = ()) -> dict[str, tuple[Client, Match]]:
    """Each simulated radio owns its own key. Peers know the public contact keys."""
    keys = {}
    if sign:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        keys = {role: Ed25519PrivateKey.generate() for role in sign}
    contacts = {role: key.public_key().public_bytes_raw() for role, key in keys.items()}
    peers = {}
    for role in ("X", "O", "S"):
        endpoint = network.connect(role)
        signer = keys[role].sign if role in keys else None
        client = Client(endpoint)
        match = Match(match_id, role, x_key=contacts.get("X"), o_key=contacts.get("O"),
                      signer=signer, rng=Random(0))
        client.add(match)
        endpoint.receive = client.receive
        peers[role] = client, match
    return peers


def scripted(sign: tuple[str, ...] = ()) -> None:
    def impair(datagram: Datagram, receiver: str) -> tuple[float, ...]:
        frame = Frame.decode(datagram.payload)
        if receiver == "S":
            auth = "signed" if frame.signature else "unsigned"
            print(f"  {datagram.sender} sends {frame.operation.name} {frame.turn} "
                  f"(attempt {frame.attempt}, {auth}, {len(datagram.payload)} bytes)")
        if frame.turn == 0 and frame.operation == Operation.ACK and frame.attempt == 0:
            return ()
        if frame.turn == 0 and frame.operation == Operation.TURN and receiver == "O":
            return (0, 1)
        return (0,)

    network = Network(impair)
    match_id = 0x12345678
    peers = setup(network, match_id, sign=sign)
    x, x_match = peers["X"]
    print(f"Simulated Tic-tac-toe match 0x{match_id:08X}")
    x.play(x_match, now=network.now)
    network.advance(60)
    print("Initialisation ACK lost. X retries after backoff.")
    x.poll(network.now)
    network.advance()
    for turn, cell in enumerate((4, 0, 3, 1, 5), start=1):
        role = actor(turn)
        client, match = peers[role]
        receiver, _ = peers[other(role)]
        # On the first two moves the opponent is ready to play straight away.
        receiver.transport.receive = partial(receiver.receive, defer_ack=turn in (1, 2))
        client.play(match, cell, now=network.now, ack_requested=turn != 4)
        if turn in (2, 3):
            print(f"  Turn {turn} also acknowledges turn {turn - 1}.")
        network.advance()
    print(peers["S"][1].render())
    if any(match.board != x_match.board or match.result != "X" or match.pending
           for _, match in peers.values()):
        raise RuntimeError("simulation did not converge")
    print("X wins. Both players and the passive spectator agree.")


def interactive(sign: tuple[str, ...] = ()) -> None:
    network = Network()
    peers = setup(network, new_match_id(), sign=sign)
    x, match = peers["X"]
    x.play(match, now=network.now)
    network.advance()
    print("Two local players share this terminal. Enter a cell 0-8 or q to quit.")
    print("0 | 1 | 2\n3 | 4 | 5\n6 | 7 | 8")
    while match.result is None:
        print("\n" + match.render())
        role = actor(match.next_turn)
        try:
            answer = input(f"{role} to play: ").strip()
        except EOFError:
            return
        if answer.lower() == "q":
            return
        client, current = peers[role]
        try:
            client.play(current, int(answer), now=network.now)
        except ValueError as exc:
            print(f"Choose an empty cell from 0 to 8 ({exc}).")
        network.advance()
    print("\n" + peers["S"][1].render())
    print("Draw." if match.result == "draw" else f"{match.result} wins.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactive", action="store_true", help="play from a shared terminal")
    parser.add_argument("--sign", choices=("X", "O"), nargs="+", default=(),
                        help="simulate signatures for these players, e.g. --sign O or --sign X O")
    args = parser.parse_args()
    try:
        (interactive if args.interactive else scripted)(tuple(args.sign))
    except ModuleNotFoundError as exc:
        if exc.name != "cryptography":
            raise
        parser.exit(2, "Install signing support with pip install '.[signing]'.\n")


if __name__ == "__main__":
    main()
