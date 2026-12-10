import unittest

from mcgp.companion import LinkError, UsbCompanion, flood_command
from mcgp.protocol import Frame, ProtocolError
from mcgp.tic_tac_toe import GAME_ID
from mcgp.transport import Datagram, TransportError

PAYLOAD = bytes.fromhex("0410007856341201000004")
TEST_KEY = b"test key fixture"


def host_frame(prefix, body):
    return prefix + len(body).to_bytes(2, "little") + body


def channel_info(slot, key=TEST_KEY):
    return bytes((0x12, slot)) + b"Test".ljust(32, b"\0") + key


class Stream:
    def __init__(self, *frames):
        self.incoming = bytearray(b"".join(host_frame(b">", frame) for frame in frames))
        self.outgoing = []

    def read(self, size):
        size = min(1, size)  # Exercise fragmented USB messages.
        result = bytes(self.incoming[:size])
        del self.incoming[:size]
        return result

    def write(self, data):
        self.outgoing.append(data)
        return len(data)


class CompanionTests(unittest.TestCase):
    def test_verified_flood_bytes_and_host_framing(self):
        expected = bytes.fromhex("3e01ffffff0410007856341201000004")
        self.assertEqual(flood_command(1, PAYLOAD), expected)
        stream = Stream(b"\x05", channel_info(1), b"\x83", b"\x00")
        radio = UsbCompanion(stream, 1)
        radio.start()
        radio.send(radio.channel, PAYLOAD)
        self.assertEqual(stream.outgoing, [host_frame(b"<", b"\x01" + bytes(7) + b"MCGP"),
                                          host_frame(b"<", b"\x1f\x01"),
                                          host_frame(b"<", expected)])
        with self.assertRaises(TransportError):
            radio.send("other-channel", PAYLOAD)

    def test_inbound_queue_path_metadata_and_datagram_filter(self):
        direct = bytes.fromhex("1bf0112201ffffff0b") + PAYLOAD
        flooded = bytes.fromhex("1bf000000143ffff0b") + PAYLOAD
        wrong_slot = bytes.fromhex("1b0000000243ffff0b") + PAYLOAD
        wrong_type = bytes.fromhex("1b000000014301ff0b") + PAYLOAD
        wrong_size = bytes.fromhex("1b0000000143ffff0a") + PAYLOAD
        overlong = bytes.fromhex("1b0000000143ffffa6") + b"x" * 166
        stream = Stream(b"\x05", channel_info(1), b"\x08existing chat", b"\x1b", wrong_slot,
                        wrong_type, wrong_size, overlong, flooded, direct, b"\x0a")
        radio = UsbCompanion(stream, 1)
        radio.start()
        self.assertEqual(radio.poll(), [Datagram(radio.channel, PAYLOAD)] * 2)
        self.assertEqual(stream.outgoing[2:], [b"<\x01\x00\x0a"] * 9)

    def test_binding_survives_slot_moves_and_separates_keys_and_types(self):
        bindings = []
        for slot, key, outer in ((1, TEST_KEY, 0xFFFF), (2, TEST_KEY, 0xFFFF),
                                 (1, b"another test key", 0xFFFF), (1, TEST_KEY, 0xFF01)):
            radio = UsbCompanion(Stream(b"\x05", channel_info(slot, key)), slot, data_type=outer)
            with self.assertRaises(LinkError):
                radio.poll()
            radio.start()
            bindings.append(radio.channel)
        self.assertEqual(bindings[0], bindings[1])
        self.assertEqual(len(set(bindings)), 3)
        with self.assertRaisesRegex(LinkError, "unconfigured"):
            UsbCompanion(Stream(b"\x05", channel_info(1, bytes(16))), 1).start()

    def test_command_errors_and_boundaries(self):
        for slot, data_type in ((-1, 0xFFFF), (255, 0xFFFF), (0, 0), (0, 0xFF), (0, 0x01A0), (0, 65536)):
            with self.assertRaises(ProtocolError):
                flood_command(slot, PAYLOAD, data_type)
        with self.assertRaises(ProtocolError):
            flood_command(1, b"x" * 166)
        self.assertEqual(len(flood_command(1, Frame(GAME_ID, 1, 0, b"x" * 155).encode())), 170)
        radio = UsbCompanion(Stream(b"\x05", channel_info(1), b"\x01\x03", b"\x01\x06"), 1)
        radio.start()
        with self.assertRaisesRegex(TransportError, "queue full"):
            radio.send(radio.channel, PAYLOAD)
        with self.assertRaisesRegex(LinkError, "error 6"):
            radio.send(radio.channel, PAYLOAD)
        with self.assertRaisesRegex(LinkError, "invalid companion response size"):
            UsbCompanion(Stream(b"x" * 177), 1).start()
