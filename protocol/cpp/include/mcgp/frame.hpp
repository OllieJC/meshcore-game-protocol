#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstddef>
#include <utility>
#include <functional>
#include <stdexcept>
#include <vector>

namespace mcgp {

using Bytes = std::vector<std::uint8_t>;
using KeyPrefix = std::array<std::uint8_t, 4>;
using Sender = KeyPrefix;
using PublicKey = std::array<std::uint8_t, 32>;
using Signature = std::array<std::uint8_t, 64>;
using Signer = std::function<Signature(const Bytes&)>;
constexpr std::size_t header_size = 12;
constexpr std::size_t max_frame_size = 165;
constexpr std::uint8_t signed_bit = 0x20;
constexpr std::uint8_t recipient_bit = 0x04;
constexpr std::uint8_t ack_digest_bit = 0x10;
constexpr std::size_t ack_digest_size = 4;
enum class Operation : std::uint8_t { turn = 0, ack = 1 };

// C++11 optional value for the codec and game APIs. Stores the value inline.
template<typename T>
class Optional {
public:
    Optional() = default;
    Optional(T value) : value_(std::move(value)), present_(true) {}

    bool has_value() const { return present_; }
    explicit operator bool() const { return present_; }
    void reset() { value_ = T{}; present_ = false; }
    T& emplace() {
        value_ = T{};
        present_ = true;
        return value_;
    }

    T& value() { require_value(); return value_; }
    const T& value() const { require_value(); return value_; }
    T& operator*() { return value(); }
    const T& operator*() const { return value(); }
    T* operator->() { return &value(); }
    const T* operator->() const { return &value(); }

    friend bool operator==(const Optional& a, const Optional& b) {
        return a.present_ == b.present_ && (!a.present_ || a.value_ == b.value_);
    }

private:
    void require_value() const {
        if (!present_) throw std::logic_error("empty optional value");
    }
    T value_{};
    bool present_ = false;
};

inline Sender sender_prefix(const PublicKey& key) {
    return {{key[0], key[1], key[2], key[3]}};
}

struct Frame {
    Optional<Sender> sender;  // Required before encoding, including when all four bytes are zero.
    std::uint16_t game_id = 0;
    std::uint32_t match_id = 0;
    std::uint32_t turn = 0;
    Bytes body;
    Operation operation = Operation::turn;
    Optional<KeyPrefix> recipient;
    std::uint8_t attempt = 0;
    Optional<Signature> signature;
    Optional<std::uint32_t> ack_digest;
};

inline std::uint32_t payload_digest(const Bytes& body) {
    // CRC-32/ISO-HDLC, using the reflected polynomial for least-significant-bit first input.
    std::uint32_t crc = 0xffffffffu;
    for (auto byte : body) {
        crc ^= byte;
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (crc & 1u) ? (crc >> 1) ^ 0xedb88320u : crc >> 1;
    }
    return crc ^ 0xffffffffu;
}

inline void validate(const Frame& f, bool signed_packet) {
    if (!f.sender) throw std::invalid_argument("missing sender prefix");
    if (f.game_id < 0x10 || f.game_id == 0xffff || !f.match_id || f.match_id > 0xffff || f.turn > 0xffff)
        throw std::invalid_argument("invalid game, match or turn identifier");
    if (f.operation != Operation::turn && f.operation != Operation::ack)
        throw std::invalid_argument("reserved operation");
    if (f.attempt > 3) throw std::invalid_argument("invalid attempt");
    if (f.ack_digest && f.operation == Operation::turn && f.turn == 0)
        throw std::invalid_argument("initial TURN cannot acknowledge a previous TURN");
    const auto trailers = (signed_packet ? Signature{}.size() : 0) + (f.ack_digest ? ack_digest_size : 0);
    if (f.body.size() > max_frame_size - header_size - (f.recipient ? KeyPrefix{}.size() : 0) - trailers)
        throw std::invalid_argument("game body too large");
}

namespace detail {
inline void append_le(Bytes& out, std::uint32_t value, unsigned width) {
    for (unsigned i = 0; i < width; ++i)
        out.push_back(static_cast<std::uint8_t>(value >> (i * 8)));
}

inline std::uint32_t read_le(const Bytes& in, std::size_t offset, unsigned width) {
    std::uint32_t value = 0;
    for (unsigned i = 0; i < width; ++i)
        value |= std::uint32_t(in[offset + i]) << (i * 8);
    return value;
}

inline Bytes message(const Frame& f, bool signed_packet) {
    validate(f, signed_packet);
    const auto flags = (signed_packet ? signed_bit : 0) | (f.ack_digest ? ack_digest_bit : 0) |
                       (static_cast<unsigned>(f.operation) << 3) |
                       (f.recipient ? recipient_bit : 0) | f.attempt;
    Bytes out;
    append_le(out, flags, 2);
    out.insert(out.end(), f.sender->begin(), f.sender->end());
    if (f.recipient) out.insert(out.end(), f.recipient->begin(), f.recipient->end());
    append_le(out, f.game_id, 2);
    append_le(out, f.match_id, 2);
    append_le(out, f.turn, 2);
    out.insert(out.end(), f.body.begin(), f.body.end());
    if (f.ack_digest) append_le(out, *f.ack_digest, ack_digest_size);
    return out;
}
} // namespace detail

inline Bytes signing_bytes(const Frame& f) { return detail::message(f, true); }

inline Bytes encode(const Frame& f) {
    auto out = detail::message(f, f.signature.has_value());
    if (f.signature) out.insert(out.end(), f.signature->begin(), f.signature->end());
    return out;
}

// Structural decoding only. Verify a signed packet against the expected contact before use.
inline Frame decode(const Bytes& raw) {
    if (raw.size() < header_size || raw.size() > max_frame_size)
        throw std::invalid_argument("invalid frame length");
    const auto flags = detail::read_le(raw, 0, 2);
    if (flags >> 13) throw std::invalid_argument("unsupported version");
    if (flags & 0x1fc0u) throw std::invalid_argument("reserved flags must be zero");
    const std::size_t extra = (flags & recipient_bit) ? KeyPrefix{}.size() : 0;
    const auto header_end = header_size + extra;
    if (raw.size() < header_end) throw std::invalid_argument("truncated header");
    Frame f;
    auto body_end = raw.size();
    if (flags & signed_bit) {
        if (raw.size() < header_end + Signature{}.size())
            throw std::invalid_argument("truncated signature");
        auto& sig = f.signature.emplace();
        body_end -= sig.size();
        std::copy(raw.begin() + body_end, raw.end(), sig.begin());
    }
    if (flags & ack_digest_bit) {
        if (body_end < header_end + ack_digest_size) throw std::invalid_argument("truncated ACK digest");
        body_end -= ack_digest_size;
        f.ack_digest = detail::read_le(raw, body_end, ack_digest_size);
    }
    f.sender = Sender{{raw[2], raw[3], raw[4], raw[5]}};
    if (extra) f.recipient = KeyPrefix{{raw[6], raw[7], raw[8], raw[9]}};
    f.game_id = static_cast<std::uint16_t>(detail::read_le(raw, 6 + extra, 2));
    f.match_id = detail::read_le(raw, 8 + extra, 2);
    f.turn = detail::read_le(raw, 10 + extra, 2);
    f.operation = static_cast<Operation>((flags >> 3) & 1);
    f.attempt = flags & 3;
    f.body.assign(raw.begin() + header_end, raw.begin() + body_end);
    validate(f, f.signature.has_value());
    return f;
}

inline Frame ack_for(const Frame& turn, const Sender& responder, Bytes body = {}, bool include_digest = false) {
    validate(turn, turn.signature.has_value());
    if (turn.operation != Operation::turn) throw std::invalid_argument("only a TURN can be acknowledged");
    if (turn.recipient && *turn.recipient != responder) throw std::invalid_argument("unexpected responder");
    Frame ack;
    ack.sender = responder;
    if (turn.recipient) ack.recipient = turn.sender;
    ack.game_id = turn.game_id;
    ack.match_id = turn.match_id;
    ack.turn = turn.turn;
    ack.attempt = turn.attempt;
    ack.operation = Operation::ack;
    ack.body = std::move(body);
    if (include_digest) ack.ack_digest = payload_digest(turn.body);
    validate(ack, false);
    return ack;
}

inline Frame retry(Frame f, std::uint8_t attempt, const Signer& signer = {}) {
    validate(f, f.signature.has_value());
    if (f.operation != Operation::turn || attempt <= f.attempt || attempt > 3)
        throw std::invalid_argument("retry unavailable");
    f.attempt = attempt;
    if (f.signature) {
        if (!signer) throw std::invalid_argument("signed retry requires a signer");
        f.signature = signer(signing_bytes(f));
    }
    return f;
}

} // namespace mcgp
