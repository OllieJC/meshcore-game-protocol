"""MeshCore USB companion datagram adapter using the public companion protocol."""

from hashlib import sha256
from time import monotonic
from typing import Protocol

from .protocol import Frame, HEADER_SIZE, MAX_FRAME, ProtocolError
from .transport import Datagram, TransportError

DEV_DATA_TYPE = 0xFFFF
MAX_HOST_FRAME = 176


class LinkError(TransportError):
    """Reconnect before issuing another command on this USB stream."""


class ByteStream(Protocol):
    def read(self, size: int) -> bytes: ...
    def write(self, data: bytes) -> int: ...


def _binding(channel_index: int, data_type: int) -> None:
    if type(channel_index) is not int or not 0 <= channel_index <= 254:
        raise ProtocolError("invalid companion channel index")
    if type(data_type) is not int or not 0xFF00 <= data_type <= 0xFFFF:
        raise ProtocolError("the alpha adapter accepts MeshCore development data types only")


def flood_command(channel_index: int, payload: bytes, data_type: int = DEV_DATA_TYPE) -> bytes:
    """Construct the companion command body for a valid MCGP flood datagram."""
    _binding(channel_index, data_type)
    Frame.decode(payload)
    return bytes((0x3E, channel_index, 0xFF)) + data_type.to_bytes(2, "little") + payload


class UsbCompanion:
    """Bind one companion slot to a stable local channel name.

    The caller owns the USB connection and must serialise calls. Use a stream
    with finite read/write timeouts, such as pyserial.Serial.
    """

    def __init__(self, stream: ByteStream, channel_index: int, *,
                 data_type: int = DEV_DATA_TYPE) -> None:
        _binding(channel_index, data_type)
        self.stream = stream
        self.channel_index = channel_index
        self._channel: str | None = None
        self.data_type = data_type

    @property
    def channel(self) -> str:
        if self._channel is None:
            raise LinkError("start the companion before using its channel")
        return self._channel

    def start(self) -> None:
        self._channel = None
        self._request(b"\x01" + bytes(7) + b"MCGP", (0x05,))
        info = self._request(bytes((0x1F, self.channel_index)), (0x12,))
        if len(info) != 50 or info[1] != self.channel_index or not any(info[34:50]):
            raise LinkError("invalid or unconfigured companion channel")
        digest = sha256(b"MCGP channel binding\x00" + info[34:50]).hexdigest()
        self._channel = f"meshcore-{self.data_type:04x}-{digest}"

    def send(self, channel: str, payload: bytes) -> None:
        if channel != self.channel:
            raise TransportError("unknown companion channel binding")
        self._request(flood_command(self.channel_index, payload, self.data_type), (0x00,))

    def poll(self) -> list[Datagram]:
        """Read up to 16 inbox entries, returning matching game datagrams."""
        channel = self.channel
        datagrams = []
        for _ in range(16):
            frame = self._request(b"\x0a", (0x07, 0x08, 0x0A, 0x10, 0x11, 0x1B))
            if frame[0] == 0x0A:
                break
            if frame[0] == 0x1B and len(frame) >= 9:
                length = frame[8]
                if (frame[4] == self.channel_index
                        and int.from_bytes(frame[6:8], "little") == self.data_type
                        and HEADER_SIZE <= length <= MAX_FRAME and len(frame) == 9 + length):
                    datagrams.append(Datagram(channel, frame[9:]))
        return datagrams

    def _read(self, size: int, deadline: float) -> bytes:
        data = bytearray()
        while len(data) < size and monotonic() < deadline:
            data.extend(self.stream.read(size - len(data)))
        if len(data) != size:
            raise LinkError("companion response timed out")
        return bytes(data)

    def _request(self, command: bytes, expected: tuple[int, ...]) -> bytes:
        envelope = b"<" + len(command).to_bytes(2, "little") + command
        if self.stream.write(envelope) != len(envelope):
            raise LinkError("incomplete USB command write")
        deadline = monotonic() + 3
        while True:
            if self._read(1, deadline) != b">":
                continue
            size = int.from_bytes(self._read(2, deadline), "little")
            if not 1 <= size <= MAX_HOST_FRAME:
                raise LinkError("invalid companion response size")
            frame = self._read(size, deadline)
            if frame[0] in expected:
                return frame
            if frame[0] == 0x01:
                code = frame[1] if len(frame) > 1 else None
                if code == 3 and command[0] == 0x3E:
                    raise TransportError("companion transmit queue full")
                raise LinkError(f"companion rejected command 0x{command[0]:02X}: error {code}")
            if frame[0] < 0x80:
                raise LinkError("unexpected companion command response")
