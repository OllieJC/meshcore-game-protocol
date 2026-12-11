"""Play locally or run a scripted two-player game with a passive spectator."""

import argparse
from queue import Empty, Queue
from threading import Thread
from time import monotonic

from mcgp.protocol import Frame, Operation, new_match_id
from mcgp.simulation import Network
from mcgp_tictactoe.match import Client, Match, actor
from mcgp.transport import Datagram


def setup(network: Network, match_id: int, *, sign: tuple[str, ...] = (),
          ack_digest: bool = False) -> dict[str, tuple[Client, Match]]:
    """Each simulated radio owns its own key. Peers know the public contact keys."""
    keys = {}
    if sign:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        keys = {role: Ed25519PrivateKey.generate() for role in sign}
    # Published example identities for the unsigned simulated radios.
    contacts = {
        "X": bytes.fromhex("03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"),
        "O": bytes.fromhex("29acbae141bccaf0b22e1a94d34d0bc7361e526d0bfe12c89794bc9322966dd7"),
    }
    contacts.update({role: key.public_key().public_bytes_raw() for role, key in keys.items()})
    peers = {}
    for role in ("X", "O", "S"):
        endpoint = network.connect(role)
        signer = keys[role].sign if role in keys else None
        client = Client(endpoint)
        match = Match(match_id, role, x_key=contacts["X"], o_key=contacts["O"],
                      signer=signer, send_ack_digest=ack_digest, clock=lambda: network.now)
        client.add(match)
        endpoint.receive = client.receive
        peers[role] = client, match
    return peers


def scripted(sign: tuple[str, ...] = (), ack_digest: bool = False) -> None:
    def impair(datagram: Datagram, receiver: str) -> tuple[float, ...]:
        frame = Frame.decode(datagram.payload)
        if receiver == "S":
            auth = "signed" if frame.signature else "unsigned"
            digest = f", ACK digest 0x{frame.ack_digest:08x}" if frame.ack_digest is not None else ""
            print(f"  {network.now / 60:4.0f} min  {datagram.sender} sends {frame.operation.name} "
                  f"{frame.turn} (attempt {frame.attempt}, {auth}{digest}, {len(datagram.payload)} bytes)")
        if frame.operation == Operation.TURN and frame.turn == 1 and receiver == "O":
            if frame.attempt == 0:
                return ()  # The first move is lost on the way to O.
            return (0, 1)  # A duplicate retry must not restart the reply window.
        return (0,)

    network = Network(impair)
    peers = setup(network, 0x12345678, sign=sign, ack_digest=ack_digest)
    x, x_match = peers["X"]
    o, o_match = peers["O"]

    def advance(minutes: int = 0) -> None:
        network.advance(minutes * 60)
        for client, _ in peers.values():
            client.poll()
        network.advance()

    print("Simulated Tic-tac-toe. Times use the virtual clock.")
    x.play(x_match)
    advance()
    x.play(x_match, 4)
    advance(6)  # X retries move 1. O accepts it for the first time.
    advance(2)
    o.play(o_match, 0)
    advance()
    print("O's turn 2 confirms X's turn 1. X's retry timer stops.")
    advance(3)  # X is thinking. Its device acknowledges O's move automatically.
    print("X has acknowledged turn 2 and can still play later.")
    for role, cell in (("X", 3), ("O", 1), ("X", 5)):
        client, match = peers[role]
        client.play(match, cell)
        advance()
    print(peers["S"][1].render())
    if any(match.board != x_match.board or match.result != "X" or match.pending
           for _, match in peers.values()):
        raise RuntimeError("simulation did not converge")
    print("X wins. Both players and the passive spectator agree.")


def interactive(sign: tuple[str, ...] = (), ack_digest: bool = False) -> None:
    network = Network()
    peers = setup(network, new_match_id(), sign=sign, ack_digest=ack_digest)
    x, match = peers["X"]
    x.play(match, now=network.now)
    network.advance()
    print("Two local players share this terminal. Enter a cell 0-8 or q to quit.")
    print("0 | 1 | 2\n3 | 4 | 5\n6 | 7 | 8")
    # Keep the game loop running while the terminal is waiting for a person.
    started = monotonic()
    answers: Queue[str] = Queue(maxsize=1)

    def read_cell(prompt: str) -> None:
        try:
            answers.put(input(prompt).strip())
        except EOFError:
            answers.put("q")

    while match.result is None:
        print("\n" + match.render())
        role = actor(match.next_turn)
        Thread(target=read_cell, args=(f"{role} to play: ",), daemon=True).start()
        while True:
            network.advance(max(0, monotonic() - started - network.now))
            for peer, _ in peers.values():
                peer.poll()
            network.advance()
            try:
                answer = answers.get(timeout=0.25)
                break
            except Empty:
                continue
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
    parser.add_argument("--ack-digest", action="store_true", help="include a four-byte CRC-32/ISO-HDLC in replies")
    args = parser.parse_args()
    try:
        (interactive if args.interactive else scripted)(tuple(args.sign), args.ack_digest)
    except ModuleNotFoundError as exc:
        if exc.name != "cryptography":
            raise
        parser.exit(2, "Install signing support with pip install 'mcgp-tic-tac-toe[signing]'.\n")


if __name__ == "__main__":
    main()
