import json
from pathlib import Path
import unittest

from mcgp.companion import LinkError, UsbCompanion, flood_command
from mcgp.protocol import MAX_SIGNED_BODY, Frame, ProtocolError
from mcgp.transport import Datagram, TransportError

from wire_fixtures import PRIVATE_KEYS, PUBLIC_KEYS

VECTORS = Path(__file__).resolve().parents[2] / "test-vectors.json"
PACKET = next(row for row in json.loads(VECTORS.read_text())["valid"]
              if row["name"] == "experimental acknowledged TURN")
PAYLOAD = bytes.fromhex(PACKET["frame_hex"])
SELF_INFO = b"\x05" + bytes(3) + PUBLIC_KEYS["A"]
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
        expected = bytes.fromhex("3e01ffffff") + PAYLOAD
        self.assertEqual(flood_command(1, PAYLOAD), expected)
        stream = Stream(SELF_INFO, channel_info(1), b"\x83", b"\x00")
        radio = UsbCompanion(stream, 1)
        radio.start()
        radio.send(radio.channel, PAYLOAD)
        self.assertEqual(stream.outgoing, [host_frame(b"<", b"\x01" + bytes(7) + b"MCGP"),
                                          host_frame(b"<", b"\x1f\x01"),
                                          host_frame(b"<", expected)])
        with self.assertRaises(TransportError):
            radio.send("other-channel", PAYLOAD)

    def test_stock_signing_preserves_the_radio_identity_and_input(self):
        message = bytes.fromhex(PACKET["signing_bytes_hex"])
        signature = bytes.fromhex(PACKET["signature_hex"])
        start = b"\x13\x00\x00\x20\x00\x00"
        stream = Stream(SELF_INFO, channel_info(1), start, b"\x00", b"\x14" + signature)
        radio = UsbCompanion(stream, 1)
        radio.start()
        self.assertEqual(radio.public_key, PUBLIC_KEYS["A"])
        self.assertEqual(radio.sign(message), signature)
        self.assertEqual(stream.outgoing[2:], [
            host_frame(b"<", b"\x21"), host_frame(b"<", b"\x22" + message),
            host_frame(b"<", b"\x23"),
        ])
        PRIVATE_KEYS["A"].public_key().verify(signature, message)

    def test_signed_maximum_reply_passes_all_four_crc_bytes_to_radio(self):
        body = bytes(range(81))
        reply = Frame(0xFF00, 1, 2, body, recipient=PUBLIC_KEYS["B"][:4], ack_digest=0xD56F2B94, sender=PUBLIC_KEYS["A"][:4])
        message = bytes.fromhex("340003a107bf29acbae100ff01000200") + body + bytes.fromhex("942b6fd5")
        signature = PRIVATE_KEYS["A"].sign(message)
        stream = Stream(SELF_INFO, channel_info(1), bytes.fromhex("130000200000"),
                        bytes(1), bytes([0x14]) + signature)
        radio = UsbCompanion(stream, 1)
        radio.start()
        signed = reply.sign(radio.sign)
        self.assertEqual(stream.outgoing[-2], host_frame(b"<", bytes([0x22]) + message))
        self.assertEqual(signed.encode(), message + signature)
        self.assertEqual(len(signed.encode()), 165)

    def test_companion_signing_limits_and_response_sizes(self):
        message = bytes(101)  # 165-byte frame with a 64-byte trailer
        start = b"\x13\x00\x00\x20\x00\x00"
        stream = Stream(SELF_INFO, channel_info(1), start, b"\x00", b"\x14bad")
        radio = UsbCompanion(stream, 1)
        radio.start()
        for length in (9, 102):
            with self.assertRaises(ProtocolError):
                radio.sign(bytes(length))
        with self.assertRaisesRegex(LinkError, "signature length"):
            radio.sign(message)
        self.assertEqual(stream.outgoing[-2], host_frame(b"<", b"\x22" + message))
        with self.assertRaisesRegex(LinkError, "public key"):
            UsbCompanion(Stream(b"\x05"), 1).start()

    def test_inbound_queue_path_metadata_and_datagram_filter(self):
        direct = bytes.fromhex("1bf0112201ffffff4d") + PAYLOAD
        flooded = bytes.fromhex("1bf000000143ffff4d") + PAYLOAD
        wrong_slot = bytes.fromhex("1b0000000243ffff4d") + PAYLOAD
        wrong_type = bytes.fromhex("1b000000014301ff4d") + PAYLOAD
        wrong_size = bytes.fromhex("1b0000000143ffff4c") + PAYLOAD
        overlong = bytes.fromhex("1b0000000143ffffa6") + b"x" * 166
        stream = Stream(SELF_INFO, channel_info(1), b"\x08existing chat", b"\x1b", wrong_slot,
                        wrong_type, wrong_size, overlong, flooded, direct, b"\x0a")
        radio = UsbCompanion(stream, 1)
        radio.start()
        self.assertEqual(radio.poll(), [Datagram(radio.channel, PAYLOAD)] * 2)
        self.assertEqual(stream.outgoing[2:], [b"<\x01\x00\x0a"] * 9)

    def test_short_game_datagram_traverses_usb_without_a_signature(self):
        payload = Frame(0xFF00, 1, 1, b"\x04", sender=PUBLIC_KEYS["A"][:4]).encode()
        inbound = bytes.fromhex("1b0000000143ffff0d") + payload
        stream = Stream(SELF_INFO, channel_info(1), inbound, b"\x0a")
        radio = UsbCompanion(stream, 1)
        radio.start()
        self.assertEqual(radio.poll(), [Datagram(radio.channel, payload)])
        self.assertEqual(flood_command(1, payload)[5:], payload)

    def test_binding_survives_slot_moves_and_separates_keys_and_types(self):
        bindings = []
        for slot, key, outer in ((1, TEST_KEY, 0xFFFF), (2, TEST_KEY, 0xFFFF),
                                 (1, b"another test key", 0xFFFF), (1, TEST_KEY, 0xFF01)):
            radio = UsbCompanion(Stream(SELF_INFO, channel_info(slot, key)), slot, data_type=outer)
            with self.assertRaises(LinkError):
                radio.poll()
            radio.start()
            bindings.append(radio.channel)
        self.assertEqual(bindings[0], bindings[1])
        self.assertEqual(len(set(bindings)), 3)
        with self.assertRaisesRegex(LinkError, "unconfigured"):
            UsbCompanion(Stream(SELF_INFO, channel_info(1, bytes(16))), 1).start()

    def test_command_errors_and_boundaries(self):
        for slot, data_type in ((-1, 0xFFFF), (255, 0xFFFF), (0, 0), (0, 0xFF), (0, 0x01A0), (0, 65536)):
            with self.assertRaises(ProtocolError):
                flood_command(slot, PAYLOAD, data_type)
        with self.assertRaises(ProtocolError):
            flood_command(1, b"x" * 166)
        self.assertEqual(len(flood_command(1, Frame(0xFF00, 1, 0, b"x" * MAX_SIGNED_BODY, signature=bytes(64), sender=PUBLIC_KEYS["A"][:4]).encode())), 170)
        radio = UsbCompanion(Stream(SELF_INFO, channel_info(1), b"\x01\x03", b"\x01\x06"), 1)
        radio.start()
        with self.assertRaisesRegex(TransportError, "queue full"):
            radio.send(radio.channel, PAYLOAD)
        with self.assertRaisesRegex(LinkError, "error 6"):
            radio.send(radio.channel, PAYLOAD)
        with self.assertRaisesRegex(LinkError, "invalid companion response size"):
            UsbCompanion(Stream(b"x" * 177), 1).start()
