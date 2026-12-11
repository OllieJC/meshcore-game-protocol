"""Run a scripted player or passive spectator on a standard USB companion radio."""

import argparse
from pathlib import Path
from random import SystemRandom
from time import sleep

from mcgp.companion import LinkError, UsbCompanion
from mcgp.protocol import Frame, ProtocolError
from mcgp_tictactoe.match import Client, Match
from mcgp.transport import TransportError

MOVES = {"X": (4, 3, 5, 7, 8), "O": (0, 1, 2, 6)}


def contact_key(value: str) -> bytes:
    try:
        key = bytes.fromhex(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a 32-byte public key in hex") from exc
    if len(key) != 32:
        raise argparse.ArgumentTypeError("expected a 32-byte public key in hex")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="USB serial port")
    parser.add_argument("role", choices=("X", "O", "S"))
    parser.add_argument("match_id", type=lambda value: int(value, 0), help="shared non-zero 16-bit ID")
    parser.add_argument("--channel-index", required=True, type=int, help="configured test channel slot")
    parser.add_argument("--x-key", type=contact_key, help="verified X radio public key in hex")
    parser.add_argument("--o-key", type=contact_key, help="verified O radio public key in hex")
    parser.add_argument("--ack-digest", action="store_true", help="include a four-byte CRC-32/ISO-HDLC in replies")
    parser.add_argument("--sign", action="store_true", help="sign this player's TURNs and ACKs")
    parser.add_argument("--require-signatures", action="store_true",
                        help="require both players to sign every TURN and ACK")
    parser.add_argument("--state", required=True, type=Path, help="local state file for this participant")
    parser.add_argument("--moves", type=int, nargs="+", choices=range(9), help="scripted cell order")
    args = parser.parse_args()
    try:
        import serial
    except ImportError:
        parser.exit(2, "Install the optional companion dependencies with pip install 'mcgp-tic-tac-toe[companion]'.\n")
    try:
        with serial.Serial(args.port, 115200, timeout=0.1, write_timeout=1) as stream:
            radio = UsbCompanion(stream, args.channel_index)
            radio.start()
            expected = {"X": args.x_key, "O": args.o_key}
            if args.role in expected:
                if expected[args.role] not in (None, radio.public_key):
                    raise ProtocolError("connected companion does not match the selected player key")
                expected[args.role] = radio.public_key
            signing = args.role != "S" and (args.sign or args.require_signatures)
            match = Match(args.match_id, args.role, channel=radio.channel,
                          x_key=expected["X"], o_key=expected["O"], path=args.state,
                          rng=SystemRandom(), send_ack_digest=args.ack_digest,
                          require_signatures=args.require_signatures, signer=radio.sign if signing else None)
            client = Client(radio)
            client.add(match)
            print("USB companion connected. Keep running to service late retries. Ctrl+C exits.")
            run(client, match, radio, args.moves)
    except KeyboardInterrupt:
        pass
    except (OSError, ProtocolError) as exc:
        parser.exit(1, f"{exc}\n")


def run(client: Client, match: Match, radio: UsbCompanion, moves: list[int] | None) -> None:
    previous = None
    cell_order = moves or MOVES.get(match.role, ())
    while True:
        for datagram in radio.poll():
            try:
                pending = match.pending
                result = client.receive(datagram)
                if result == "conflict":
                    raise ProtocolError("conflicting turn received. Check the match with the other player.")
                if result == "processed":
                    response = Frame.decode(datagram.payload)
                    trust = "verified signature" if response.signature else "unsigned"
                    print(f"Received {response.operation.name} {response.turn} ({trust}).")
                    if pending and match.pending is None:
                        print(f"Turn {pending.turn} confirmed.")
            except LinkError:
                raise
            except TransportError as exc:
                print(f"ACK submission failed: {exc}")
        try:
            client.poll()
            if match.can_play:
                if match.next_turn == 0:
                    client.play(match)
                else:
                    # Both scripts use preferences and skip cells already occupied.
                    cell = next((index for index in cell_order if match.board[index] == "."), None)
                    if cell is None:
                        raise ProtocolError("no free scripted cell. Restart with an updated --moves list.")
                    client.play(match, cell)
        except LinkError:
            raise
        except TransportError as exc:
            print(f"Packet submission failed: {exc}. Delivery remains unconfirmed.")
        current = match.next_turn, match.pending
        if current != previous:
            print(f"Accepted turns: {match.next_turn}\n{match.render()}")
            if match.result:
                print(f"Result: {match.result}")
            if match.pending:
                if match.pending.exhausted:
                    print(f"Turn {match.pending.turn}: Undelivered (no acknowledgement).")
                else:
                    print(f"Turn {match.pending.turn} awaiting confirmation (attempt {match.pending.attempt}).")
            previous = current
        sleep(0.25)


if __name__ == "__main__":
    main()
