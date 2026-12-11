#include "cpp_test_support.hpp"

using fixture::check;

void check_optional_trailers() {
    mcgp::Frame original;
    original.game_id = 0xff00;
    original.match_id = 1;
    bool missing_sender_rejected = false;
    try { mcgp::encode(original); }
    catch (const std::invalid_argument&) { missing_sender_rejected = true; }
    check(missing_sender_rejected, "encoded frame with missing sender");
    mcgp::PublicKey key{{0x00, 0xfe, 0x01, 0x80, 0xaa}};
    original.sender = mcgp::sender_prefix(key);
    check(*original.sender == mcgp::Sender{{0x00, 0xfe, 0x01, 0x80}}, "sender prefix order");
    check(mcgp::decode(mcgp::encode(original)).sender == original.sender, "lost sender prefix");
    original.operation = mcgp::Operation::ack;
    original.ack_digest = 0u;  // Acknowledges an empty setup payload.
    original.signature.emplace();
    auto copy = original;
    copy.ack_digest.reset();
    copy.signature.reset();
    check(mcgp::encode(copy).front() == 0x08, "cleared trailers still present");
    check(mcgp::encode(original).front() == 0x38, "clearing a copy changed the original");
    check(original.ack_digest.has_value() && *original.ack_digest == 0, "lost zero CRC");
}

void check_limits() {
    mcgp::Frame f;
    f.sender = mcgp::Sender{};
    f.game_id = 0xff00;
    f.match_id = 1;
    f.turn = 2;
    for (bool signed_packet : {false, true}) {
        if (signed_packet) f.signature.emplace();
        for (bool digest : {false, true}) {
            if (digest) f.ack_digest = 0xffffffffu;
            else f.ack_digest.reset();
            f.body.assign((signed_packet ? 89 : 153) - (digest ? 4 : 0), 0xff);
            auto wire = mcgp::encode(f);
            check(wire.size() == 165 && mcgp::decode(wire).body == f.body, "maximum frame");
            f.body.push_back(0);
            try { mcgp::encode(f); } catch (const std::invalid_argument&) { continue; }
            throw std::runtime_error("accepted oversized body");
        }
    }
    for (bool invalid_match : {false, true}) {
        mcgp::Frame invalid;
        invalid.game_id = 16;
        invalid.sender = mcgp::Sender{};
        invalid.match_id = invalid_match ? 65536 : 65535;
        invalid.turn = invalid_match ? 65535 : 65536;
        try { mcgp::encode(invalid); } catch (const std::invalid_argument&) { continue; }
        throw std::runtime_error("accepted overflowing 16-bit identifier");
    }
    for (unsigned flags = 0; flags < 65536; ++flags) {
        const unsigned extra = (flags & 4) ? 4 : 0;
        mcgp::Bytes wire(((flags & 32) ? 76 : 12) + ((flags & 16) ? 4 : 0) + extra, 0);
        wire[0] = static_cast<std::uint8_t>(flags);
        wire[1] = static_cast<std::uint8_t>(flags >> 8);
        wire[6 + extra] = 16;
        wire[8 + extra] = 1;
        wire[10 + extra] = 2;
        const bool valid = (flags >> 6) == 0;
        try {
            check(mcgp::encode(mcgp::decode(wire)) == wire && valid, "accepted invalid flags");
        } catch (const std::invalid_argument&) { check(!valid, "rejected valid flags"); }
    }
}

int main() try {
    check_optional_trailers();
    check_limits();
    std::string mode, wire_hex;
    while (std::cin >> mode >> wire_hex) {
        const auto wire = fixture::bytes(wire_hex);
        if (mode == "invalid") {
            try { mcgp::decode(wire); } catch (const std::invalid_argument&) { continue; }
            throw std::runtime_error("accepted malformed frame");
        }
        const auto decoded = mcgp::decode(wire);
        std::string key;
        std::cin >> key;
        if (mode == "bad-signature") {
            check(decoded.signature && !mcgp::verify(fixture::fixed<32>(key),
                  mcgp::signing_bytes(decoded), *decoded.signature), "accepted invalid signature");
            continue;
        }
        unsigned game, op, attempt;
        std::uint32_t match, turn;
        std::string sender, recipient, body, signature, acknowledged_body;
        std::int64_t digest;
        check(mode == "valid", "unknown test command");
        check(bool(std::cin >> sender >> game >> match >> turn >> op >> recipient >>
              attempt >> body >> signature >> digest >> acknowledged_body), "malformed test input");
        mcgp::Frame expected;
        expected.sender = fixture::fixed<4>(sender);
        expected.game_id = static_cast<std::uint16_t>(game);
        expected.match_id = match;
        expected.turn = turn;
        expected.operation = static_cast<mcgp::Operation>(op);
        if (recipient != "-") expected.recipient = fixture::fixed<4>(recipient);
        expected.attempt = static_cast<std::uint8_t>(attempt);
        expected.body = fixture::bytes(body);
        if (digest >= 0) {
            expected.ack_digest = static_cast<std::uint32_t>(digest);
            check(mcgp::payload_digest(fixture::bytes(acknowledged_body)) == digest, "wrong ACK digest");
        }
        if (key != "-") {
            expected.signature = fixture::fixed<64>(signature);
            check(mcgp::verify(fixture::fixed<32>(key), mcgp::signing_bytes(decoded),
                               expected.signature.value()), "signature failed");
        }
        check(mcgp::encode(expected) == wire && mcgp::encode(decoded) == wire, "codec mismatch");
        check(decoded.sender == expected.sender && decoded.game_id == game && decoded.match_id == match && decoded.turn == turn &&
              decoded.operation == expected.operation && decoded.attempt == attempt &&
              decoded.recipient == expected.recipient && decoded.body == expected.body &&
              decoded.signature == expected.signature && decoded.ack_digest == expected.ack_digest, "decoded fields differ");
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
