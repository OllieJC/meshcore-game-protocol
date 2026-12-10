"""Play locally or run a scripted two-player game with a passive spectator."""

import argparse
from random import Random

from mcgp.protocol import Frame, Operation, new_match_id
from mcgp.simulation import Network
from mcgp.tic_tac_toe import Client, Match, actor
from mcgp.transport import Datagram


def setup(network: Network, match_id: int) -> dict[str, tuple[Client, Match]]:
    peers = {}
    for role in ("X", "O", "S"):
        endpoint = network.connect(role)
        client, match = Client(endpoint), Match(match_id, role, rng=Random(0))
        client.add(match)
        endpoint.receive = client.receive
        peers[role] = client, match
    return peers


def scripted() -> None:
    def impair(datagram: Datagram, receiver: str) -> tuple[float, ...]:
        frame = Frame.decode(datagram.payload)
        if (frame.operation == Operation.ACK and receiver == "X"
                and frame.turn in (0, 1) and frame.attempt == 0):
            return ()
        if frame.operation == Operation.TURN and frame.turn == 1 and receiver == "O":
            return (0, 1)
        return (0,)

    network = Network(impair)
    match_id = 0x12345678
    peers = setup(network, match_id)
    x, x_match = peers["X"]
    print(f"Simulated Tic-tac-toe match 0x{match_id:08X}")
    x.play(x_match, now=network.now)
    network.advance(60)
    print("Initialisation ACK lost. X sends retry 1 after backoff.")
    x.poll(network.now)
    network.advance()
    for turn, cell in enumerate((4, 0, 3, 1, 5), start=1):
        player = actor(turn)
        client, match = peers[player]
        client.play(match, cell, now=network.now)
        network.advance(1)
        print(f"Turn {turn}: {player} plays cell {cell}.")
        if turn == 2:
            print("O's turn implicitly confirms X's move after the explicit ACK was lost.")
    print(peers["S"][1].render())
    if any(match.board != x_match.board or match.result != "X" or match.pending
           for _, match in peers.values()):
        raise RuntimeError("simulation did not converge")
    print("X wins. Both players and the passive spectator agree.")


def interactive() -> None:
    network = Network()
    peers = setup(network, new_match_id())
    x, match = peers["X"]
    x.play(match, now=network.now)
    network.advance()
    print("Two local players share this terminal. Enter a cell 0–8 or q to quit.")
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
    if parser.parse_args().interactive:
        interactive()
    else:
        scripted()


if __name__ == "__main__":
    main()
