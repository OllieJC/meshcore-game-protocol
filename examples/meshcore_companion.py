"""Run a scripted player or passive spectator on a standard USB companion radio."""

import argparse
from pathlib import Path
from time import monotonic, sleep

from mcgp.companion import LinkError, UsbCompanion
from mcgp.protocol import ProtocolError
from mcgp.tic_tac_toe import Client, Match
from mcgp.transport import TransportError

MOVES = {"X": (4, 3, 5, 7, 8), "O": (0, 1, 2, 6)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="USB serial port")
    parser.add_argument("role", choices=("X", "O", "S"))
    parser.add_argument("match_id", type=lambda value: int(value, 0), help="shared non-zero 32-bit ID")
    parser.add_argument("--channel-index", required=True, type=int, help="configured test channel slot")
    parser.add_argument("--state", required=True, type=Path, help="local state file for this participant")
    parser.add_argument("--moves", type=int, nargs="+", choices=range(9), help="scripted cell order")
    args = parser.parse_args()
    try:
        import serial
    except ImportError:
        parser.exit(2, "Install the optional companion dependencies with pip install '.[companion]'.\n")
    try:
        with serial.Serial(args.port, 115200, timeout=0.1, write_timeout=1) as stream:
            radio = UsbCompanion(stream, args.channel_index)
            radio.start()
            match = Match(args.match_id, args.role, channel=radio.channel, path=args.state)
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
                if client.receive(datagram) == "conflict":
                    raise ProtocolError("conflicting turn received. Check the match with the other player.")
            except LinkError:
                raise
            except TransportError as exc:
                print(f"ACK submission failed: {exc}")
        try:
            client.poll(monotonic())
            if match.can_play:
                if match.next_turn == 0:
                    client.play(match, now=monotonic())
                else:
                    # Both scripts use preferences and skip cells already occupied.
                    cell = next((index for index in cell_order if match.board[index] == "."), None)
                    if cell is None:
                        raise ProtocolError("no free scripted cell. Restart with an updated --moves list.")
                    client.play(match, cell, now=monotonic())
        except LinkError:
            raise
        except TransportError as exc:
            print(f"TURN submission failed: {exc}. Delivery remains unconfirmed.")
        current = match.next_turn, match.pending
        if current != previous:
            print(f"Accepted turns: {match.next_turn}\n{match.render()}")
            if match.result:
                print(f"Result: {match.result}")
            if match.pending:
                status = "attempts exhausted" if match.pending.exhausted else f"attempt {match.pending.attempt}"
                print(f"Turn {match.pending.turn} delivery unconfirmed ({status})")
            previous = current
        sleep(0.25)


if __name__ == "__main__":
    main()
