#pragma once

#include <mcgp/ed25519.hpp>
#include <iostream>
#include <string>

namespace fixture {
inline void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

inline mcgp::Bytes bytes(const std::string& hex) {
    if (hex == "-") return {};
    check(hex.size() % 2 == 0, "invalid hex length");
    mcgp::Bytes result;
    for (std::size_t i = 0; i < hex.size(); i += 2)
        result.push_back(static_cast<std::uint8_t>(std::stoul(hex.substr(i, 2), nullptr, 16)));
    return result;
}

inline std::string hex(const mcgp::Bytes& bytes) {
    constexpr char alphabet[] = "0123456789abcdef";
    std::string result;
    for (const auto byte : bytes) {
        result += alphabet[byte >> 4];
        result += alphabet[byte & 15];
    }
    return result;
}

template<std::size_t N>
std::array<std::uint8_t, N> fixed(const std::string& hex) {
    auto data = bytes(hex);
    check(data.size() == N, "incorrect fixed-width test input");
    std::array<std::uint8_t, N> out;
    std::copy(data.begin(), data.end(), out.begin());
    return out;
}
} // namespace fixture
