"""Deterministic datagram transport with programmable loss, duplication and delay."""

from collections.abc import Callable
from heapq import heappop, heappush
from itertools import count

from .transport import Datagram, TransportError


class Endpoint:
    def __init__(self, network: "Network", name: str, channels: frozenset[str]) -> None:
        self.network = network
        self.name = name
        self.channels = channels
        self.receive: Callable[[Datagram], object] | None = None

    def send(self, channel: str, payload: bytes) -> None:
        if channel not in self.channels:
            raise TransportError("endpoint is not on the channel")
        self.network.submit(self, channel, payload)


class Network:
    """A virtual clock and bounded delivery queue. A rule returns delivery delays.

    Zero deliveries simulate loss, multiple delays simulate duplication, and
    unequal delays permit reordering. There is no sender loopback.
    """

    def __init__(self, rule: Callable[[Datagram, str], tuple[float, ...]] | None = None) -> None:
        self.now = 0.0
        self.rule = rule
        self._endpoints: dict[str, Endpoint] = {}
        self._queue: list[tuple[float, int, Endpoint, Datagram]] = []
        self._serial = count()

    def connect(self, name: str, *channels: str) -> Endpoint:
        if name in self._endpoints or len(self._endpoints) == 32:
            raise ValueError("duplicate endpoint or endpoint limit reached")
        endpoint = Endpoint(self, name, frozenset(channels or ("local",)))
        self._endpoints[name] = endpoint
        return endpoint

    def submit(self, source: Endpoint, channel: str, payload: bytes) -> None:
        datagram = Datagram(channel, payload, source.name)
        queued = []
        for receiver in self._endpoints.values():
            if receiver is source or channel not in receiver.channels:
                continue
            delays = (0,) if self.rule is None else self.rule(datagram, receiver.name)
            for delay in delays:
                if delay < 0:
                    raise ValueError("negative delivery delay")
                if len(self._queue) + len(queued) >= 512:
                    raise TransportError("simulated delivery queue full")
                queued.append((self.now + delay, next(self._serial), receiver, datagram))
        for item in queued:
            heappush(self._queue, item)

    def advance(self, seconds: float = 0) -> None:
        """Deliver datagrams due up to the new time, including generated ACKs."""
        if seconds < 0:
            raise ValueError("clock cannot run backwards")
        target = self.now + seconds
        while self._queue and self._queue[0][0] <= target:
            self.now, _, endpoint, datagram = heappop(self._queue)
            if endpoint.receive is not None:
                endpoint.receive(datagram)
        self.now = target
