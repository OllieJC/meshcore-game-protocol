#pragma once

#include <mcgp/frame.hpp>
#include <string>
#include <utility>

namespace tic_tac_toe {

constexpr std::uint16_t game_id = 0x0010;
enum class Role { x, o, spectator };
enum class Result { accepted, duplicate, conflict, ignored };
using Verifier = std::function<bool(const mcgp::PublicKey&, const mcgp::Bytes&, const mcgp::Signature&)>;

inline Role actor(unsigned turn) { return turn == 0 || turn % 2 ? Role::x : Role::o; }
inline Role opponent(Role player) { return player == Role::x ? Role::o : Role::x; }

inline mcgp::Frame open_invitation(std::uint32_t id, const mcgp::PublicKey& key, mcgp::Signer sign = {}) {
    mcgp::Frame offer;
    offer.sender = mcgp::sender_prefix(key);
    offer.game_id = game_id;
    offer.match_id = id;
    mcgp::validate(offer, false);
    if (sign) offer.signature = sign(mcgp::signing_bytes(offer));
    return offer;
}

// One prearranged match on one channel. The host owns routing, timers and storage.
class Match {
public:
    Match(std::uint32_t id, Role role, const mcgp::PublicKey& x_key, const mcgp::PublicKey& o_key,
          Verifier verify = {}, mcgp::Signer sign = {},
          bool require_signatures = false, bool send_ack_digest = false)
        : id_(id), role_(role), x_key_(x_key), o_key_(o_key), verify_(std::move(verify)), sign_(std::move(sign)),
          required_(require_signatures), send_digest_(send_ack_digest) {
        if (role != Role::x && role != Role::o && role != Role::spectator)
            throw std::invalid_argument("invalid match role");
        if (x_key == o_key || x_key == mcgp::PublicKey{} || o_key == mcgp::PublicKey{})
            throw std::invalid_argument("two distinct player contact keys required");
        if (!id || id > 0xffff || (role == Role::spectator && sign_) || (sign_ && !verify_) ||
            (required_ && (!verify_ || (role != Role::spectator && !sign_))))
            throw std::invalid_argument("invalid match or signing configuration");
    }

    const std::string& board() const { return board_; }
    unsigned next_turn() const { return next_; }
    bool awaiting_ack() const { return pending_.has_value(); }

    std::string outcome() const {
        constexpr unsigned lines[][3] = {{0,1,2}, {3,4,5}, {6,7,8}, {0,3,6},
                                         {1,4,7}, {2,5,8}, {0,4,8}, {2,4,6}};
        for (const auto& line : lines) {
            const char mark = board_[line[0]];
            if (mark != '.' && mark == board_[line[1]] && mark == board_[line[2]])
                return std::string(1, mark);
        }
        return next_ == 10 ? "draw" : "";
    }

    // With no cell, send setup. After setup pass a cell from 0 to 8.
    mcgp::Frame play(mcgp::Optional<unsigned> cell = {}, mcgp::Optional<mcgp::KeyPrefix> recipient = {}) {
        if (withdrawn_ || role_ != actor(next_) || pending_ || !outcome().empty() ||
            cell.has_value() != (next_ != 0) || (cell && (*cell > 8 || board_[*cell] != '.')))
            throw std::invalid_argument("illegal local action");
        mcgp::Frame f;
        f.sender = mcgp::sender_prefix(key(role_));
        f.game_id = game_id;
        f.match_id = id_;
        f.turn = next_;
        f.recipient = recipient ? recipient : mcgp::Optional<mcgp::KeyPrefix>(mcgp::sender_prefix(key(opponent(role_))));
        if (cell) f.body.push_back(static_cast<std::uint8_t>(*cell));
        if (send_digest_ && (next_ >= 2 || (next_ == 1 && !history_[0].recipient))) f.ack_digest = mcgp::payload_digest(history_[next_ - 1].body);
        sign_local(f);
        if (next_ >= 2) answered_[next_ - 1] |= 1u << history_[next_ - 1].attempt;
        commit(f);
        pending_ = f;
        return f;
    }

    // Call only with a decoded MCGP frame from this match's channel.
    Result receive(const mcgp::Frame& f) {
        mcgp::validate(f, f.signature.has_value());
        if (withdrawn_ || f.game_id != game_id || f.match_id != id_ || f.turn > 9) return Result::ignored;
        const Role owner = f.turn == 0 && !f.recipient ? Role::o : actor(f.turn);
        if (f.operation == mcgp::Operation::ack) {
            if (!pending_ || pending_->turn != f.turn || f.attempt > pending_->attempt ||
                !f.body.empty() || !authentic(f, opponent(owner))) return Result::ignored;
            if (f.ack_digest && *f.ack_digest != mcgp::payload_digest(pending_->body)) return Result::ignored;
            pending_.reset();
            return Result::accepted;
        }
        if (f.turn > next_ || !authentic(f, owner)) return Result::ignored;
        if (f.ack_digest && (f.turn == 0 || (f.turn == 1 && history_[0].recipient) || *f.ack_digest != mcgp::payload_digest(history_[f.turn - 1].body)))
            return Result::ignored;
        if (f.turn < next_) {
            const auto& old = history_[f.turn];
            return old.body == f.body && old.recipient == f.recipient && old.ack_digest == f.ack_digest &&
                   old.signature.has_value() == f.signature.has_value()
                   ? Result::duplicate : Result::conflict;
        }
        if (role_ == owner || !outcome().empty()) return Result::ignored;
        if (f.turn == 0 ? !f.body.empty() :
            (f.body.size() != 1 || f.body[0] > 8 || board_[f.body[0]] != '.')) return Result::ignored;
        commit(f);
        if (pending_ && f.turn == pending_->turn + 1 && owner != role_) pending_.reset();
        return Result::accepted;
    }

    // Optional explicit ACK for an accepted attempt. A caller can instead play a reply TURN.
    mcgp::Optional<mcgp::Frame> acknowledge(const mcgp::Frame& f) {
        if (!f.recipient || f.operation != mcgp::Operation::turn || f.turn >= next_ ||
            role_ != opponent(actor(f.turn)) || receive(f) != Result::duplicate) return {};
        const auto bit = 1u << f.attempt;
        if (answered_[f.turn] & bit) return {};
        auto reply = mcgp::ack_for(f, mcgp::sender_prefix(key(role_)), {}, send_digest_);
        sign_local(reply);
        answered_[f.turn] |= bit;
        return reply;
    }

    // The host supplies its saved offer and the first eligible volunteer's contact and move.
    mcgp::Frame accept_open_reply(const mcgp::Frame& offer, const mcgp::Frame& move) {
        mcgp::validate(offer, offer.signature.has_value());
        if (role_ != Role::o || next_ || offer.game_id != game_id || offer.match_id != id_ ||
            offer.recipient || !offer.body.empty() || !authentic(offer, Role::o))
            throw std::invalid_argument("invalid local invitation");
        Match selected(*this);
        selected.commit(offer);
        if (move.turn != 1 || move.operation != mcgp::Operation::turn ||
            selected.receive(move) != Result::accepted)
            throw std::invalid_argument("invalid first move");
        auto ack = *selected.acknowledge(move);
        *this = std::move(selected);
        return ack;
    }

    void withdraw_join() {
        if (role_ != Role::x || !pending_ || pending_->turn != 1 || history_[0].recipient)
            throw std::invalid_argument("no provisional open join");
        pending_.reset();
        history_[1] = {};
        board_ = ".........";
        next_ = 1;
        withdrawn_ = true;
    }

    mcgp::Frame retry() {
        if (!pending_) throw std::invalid_argument("no pending turn");
        auto f = mcgp::retry(*pending_, pending_->attempt + 1, sign_);
        if (!authentic(f, role_)) throw std::invalid_argument("invalid local identity or recipient");
        pending_ = f;
        return f;
    }

private:
    const mcgp::PublicKey& key(Role who) const { return who == Role::x ? x_key_ : o_key_; }

    bool authentic(const mcgp::Frame& f, Role who) const {
        const auto& expected = key(who);
        if (*f.sender != mcgp::sender_prefix(expected)) return false;
        if (!f.recipient && (f.turn || f.attempt || f.operation != mcgp::Operation::turn || who != Role::o)) return false;
        if (f.recipient && *f.recipient != mcgp::sender_prefix(key(opponent(who)))) return false;
        if (!f.signature) return !required_ && *f.sender != mcgp::sender_prefix(key(opponent(who)));
        return verify_ && verify_(expected, mcgp::signing_bytes(f), *f.signature);
    }

    void sign_local(mcgp::Frame& f) const {
        if (sign_) f.signature = sign_(mcgp::signing_bytes(f));
        if (!authentic(f, role_)) throw std::invalid_argument("invalid local identity or recipient");
    }

    void commit(const mcgp::Frame& f) {
        history_[next_] = f;
        if (f.turn) board_[f.body[0]] = actor(f.turn) == Role::x ? 'X' : 'O';
        ++next_;
    }

    std::uint32_t id_;
    Role role_;
    mcgp::PublicKey x_key_, o_key_;
    Verifier verify_;
    mcgp::Signer sign_;
    bool withdrawn_ = false;
    bool required_;
    bool send_digest_;
    std::string board_ = ".........";
    unsigned next_ = 0;
    std::array<mcgp::Frame, 10> history_{};
    std::array<unsigned, 10> answered_{};
    mcgp::Optional<mcgp::Frame> pending_;
};

} // namespace tic_tac_toe
