#include <tic_tac_toe.hpp>
#include "cpp_test_support.hpp"

using tic_tac_toe::Role;

// Known test seeds only. A live integration uses a companion signing callback.
mcgp::Signature sign_fixture(Role role, const mcgp::Bytes& data) {
    std::array<std::uint8_t, 32> seed{};
    for (unsigned i = 0; i < seed.size(); ++i)
        seed[i] = static_cast<std::uint8_t>(i + (role == Role::o ? 32 : 0));
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> key(
        EVP_PKEY_new_raw_private_key(EVP_PKEY_ED25519, nullptr, seed.data(), seed.size()), EVP_PKEY_free);
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    mcgp::Signature out;
    auto size = out.size();
    fixture::check(key && ctx && EVP_DigestSignInit(ctx.get(), nullptr, nullptr, nullptr, key.get()) == 1 &&
        EVP_DigestSign(ctx.get(), out.data(), &size, data.data(), data.size()) == 1 && size == out.size(),
        "test signing failed");
    return out;
}

int main(int argc, char** argv) try {
    fixture::check(argc == 7, "expected role, match, signing mode, two keys and digest option");
    const std::string slot = argv[1], policy = argv[3];
    const Role role = slot == "X" ? Role::x : slot == "O" ? Role::o : Role::spectator;
    const auto x = fixture::fixed<32>(argv[4]), o = fixture::fixed<32>(argv[5]);
    mcgp::Signer signer;
    if (policy != "plain" && role != Role::spectator)
        signer = [role](const mcgp::Bytes& data) { return sign_fixture(role, data); };
    tic_tac_toe::Match match(static_cast<std::uint32_t>(std::stoul(argv[2])), role, x, o,
        mcgp::verify, signer, policy == "required", std::string(argv[6]) == "1");

    std::string command;
    while (std::cin >> command) {
        if (command == "offer") {
            std::cout << fixture::hex(mcgp::encode(tic_tac_toe::open_invitation(
                static_cast<std::uint32_t>(std::stoul(argv[2])), o, signer)));
        } else if (command == "select") {
            std::string offer, move;
            std::cin >> offer >> move;
            auto ack = match.accept_open_reply(mcgp::decode(fixture::bytes(offer)), mcgp::decode(fixture::bytes(move)));
            std::cout << fixture::hex(mcgp::encode(ack));
        } else if (command == "play") {
            int cell;
            std::string destination;
            std::cin >> cell >> destination;
            mcgp::Optional<mcgp::KeyPrefix> recipient;
            if (destination != "-") recipient = fixture::fixed<4>(destination);
            mcgp::Optional<unsigned> position;
            if (cell >= 0) position = static_cast<unsigned>(cell);
            std::cout << fixture::hex(mcgp::encode(match.play(position, recipient)));
        } else if (command == "retry") {
            std::cout << fixture::hex(mcgp::encode(match.retry()));
        } else if (command == "state") {
            std::cout << match.board() << ' ' << match.next_turn() << ' '
                      << match.awaiting_ack() << ' ' << match.outcome();
        } else {
            std::string raw;
            std::cin >> raw;
            auto frame = mcgp::decode(fixture::bytes(raw));
            if (command == "receive") {
                const auto result = match.receive(frame);
                using tic_tac_toe::Result;
                if (result == Result::ignored) std::cout << "ignored";
                else if (result == Result::conflict) std::cout << "conflict";
                else std::cout << "processed";
            } else if (command == "ack") {
                auto ack = match.acknowledge(frame);
                std::cout << (ack ? fixture::hex(mcgp::encode(*ack)) : "-");
            } else throw std::runtime_error("unknown test command");
        }
        std::cout << std::endl;
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
