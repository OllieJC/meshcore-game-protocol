#pragma once

#include "frame.hpp"
#include <memory>
#include <openssl/evp.h>

namespace mcgp {
using PublicKey = std::array<std::uint8_t, 32>;

// Optional OpenSSL adapter. The basic codec has no crypto library dependency.
inline bool verify(const PublicKey& contact, const Bytes& message, const Signature& signature) {
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> key(
        EVP_PKEY_new_raw_public_key(EVP_PKEY_ED25519, nullptr, contact.data(), contact.size()),
        EVP_PKEY_free);
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    if (!key || !ctx || EVP_DigestVerifyInit(ctx.get(), nullptr, nullptr, nullptr, key.get()) != 1)
        throw std::runtime_error("cannot initialise Ed25519 verification");
    return EVP_DigestVerify(ctx.get(), signature.data(), signature.size(), message.data(), message.size()) == 1;
}
} // namespace mcgp
