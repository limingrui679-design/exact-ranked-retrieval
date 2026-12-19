#pragma once

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace retrieval {

using Id = std::int64_t;
using Score = std::int64_t;
using Record = std::pair<Id, std::string>;

inline std::vector<Record> read_tsv(const std::string& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("Cannot open " + path);
    std::vector<Record> result;
    std::unordered_set<Id> ids;
    std::string line;
    while (std::getline(in, line)) {
        const auto tab = line.find('\t');
        if (tab == std::string::npos) throw std::runtime_error("Missing tab in " + path);
        Id id{};
        const char* end = line.data() + tab;
        auto parsed = std::from_chars(line.data(), end, id);
        if (parsed.ec != std::errc{} || parsed.ptr != end || id < 0 || !ids.insert(id).second)
            throw std::runtime_error("Invalid or duplicate ID in " + path);
        result.emplace_back(id, line.substr(tab + 1));
    }
    if (in.bad()) throw std::runtime_error("Read failed for " + path);
    return result;
}

inline std::vector<std::string> tokens(const std::string& text) {
    std::istringstream in(text);
    std::vector<std::string> result;
    for (std::string term; in >> term;) {
        for (char& c : term) {
            if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
        }
        result.push_back(std::move(term));
    }
    return result;
}

struct Posting { std::size_t doc; Score impact; };
struct Term {
    std::vector<Posting> postings;
    Score upper = 0;
    using Occupied = std::pair<std::size_t, Score>;
    std::vector<Score> block_upper;
    std::vector<Occupied> sparse_upper;

    // The posting list is in internal document order. A missing block contains
    // no positive impact, so both layouts return exactly the same upper bound.
    void build_bounds(std::size_t block_size, std::size_t blocks, bool adaptive) {
        std::size_t occupied = 0, last = blocks;
        for (const auto& p : postings) {
            const auto block = p.doc / block_size;
            if (block != last) ++occupied;
            last = block;
        }
        if (adaptive && occupied * sizeof(Occupied) < blocks * sizeof(Score)) {
            sparse_upper.reserve(occupied);
            for (const auto& p : postings) {
                const auto block = p.doc / block_size;
                if (sparse_upper.empty() || sparse_upper.back().first != block)
                    sparse_upper.emplace_back(block, p.impact);
                else
                    sparse_upper.back().second = std::max(sparse_upper.back().second, p.impact);
            }
        } else {
            block_upper.assign(blocks, 0);
            for (const auto& p : postings) {
                auto& maximum = block_upper[p.doc / block_size];
                maximum = std::max(maximum, p.impact);
            }
        }
    }

    Score bound(std::size_t block) const {
        if (!block_upper.empty()) return block_upper[block];
        auto it = std::lower_bound(sparse_upper.begin(), sparse_upper.end(), block,
            [](const Occupied& item, std::size_t key) { return item.first < key; });
        return it != sparse_upper.end() && it->first == block ? it->second : 0;
    }
};
using Query = std::vector<const Term*>;

struct Hit { Id doc_id; Score score; };
struct Better {
    bool operator()(const Hit& a, const Hit& b) const {
        return a.score > b.score || (a.score == b.score && a.doc_id < b.doc_id);
    }
};
struct Work {
    std::uint64_t candidates_scored{}, posting_scores_added{}, bound_checks{}, seek_calls{};
    std::uint64_t blocks_checked{}, blocks_skipped{};
};
struct Result { std::vector<Hit> hits; Work work; };

class TopK {
    std::size_t k_;
    // "Better" puts the worst retained hit on top of this heap.
    std::priority_queue<Hit, std::vector<Hit>, Better> hits_;
public:
    explicit TopK(std::size_t k) : k_(k) {
        if (!k) throw std::invalid_argument("k must be positive");
    }
    Score threshold() const { return hits_.size() == k_ ? hits_.top().score : 0; }
    void offer(Hit hit) {
        if (hit.score <= 0) return;
        if (hits_.size() < k_) hits_.push(hit);
        else if (Better{}(hit, hits_.top())) {
            hits_.pop();
            hits_.push(hit);
        }
    }
    std::vector<Hit> sorted() {
        std::vector<Hit> out;
        while (!hits_.empty()) {
            out.push_back(hits_.top());
            hits_.pop();
        }
        std::reverse(out.begin(), out.end());
        return out;
    }
};

enum class BoundLayout { adaptive, dense };

struct BoundStorage {
    std::size_t terms{}, blocks{}, sparse_terms{}, dense_slots{}, sparse_pairs{};
    std::uint64_t payload_bytes() const {
        return std::uint64_t(dense_slots) * sizeof(Score) +
               std::uint64_t(sparse_pairs) * sizeof(Term::Occupied);
    }
    std::uint64_t dense_bytes() const {
        return std::uint64_t(terms) * blocks * sizeof(Score);
    }
};

class Index {
    static constexpr std::size_t block_size = 64;
    std::vector<Id> ids_;
    std::unordered_map<std::string, Term> terms_;
    bool has_block_bounds_;

    struct Cursor {
        const Term* term;
        std::size_t at;
        std::size_t doc() const { return term->postings[at].doc; }
        void seek(std::size_t target) {
            const auto& postings = term->postings;
            auto it = std::lower_bound(postings.begin() + at, postings.end(), target,
                [](const Posting& p, std::size_t t) { return p.doc < t; });
            at = static_cast<std::size_t>(it - postings.begin());
        }
    };

public:
    explicit Index(std::vector<Record> docs, bool build_block_bounds = true,
                   BoundLayout layout = BoundLayout::adaptive)
        : has_block_bounds_(build_block_bounds) {
        if (docs.empty()) throw std::invalid_argument("Empty corpus");
        std::sort(docs.begin(), docs.end(),
                  [](const Record& a, const Record& b) { return a.first < b.first; });
        std::vector<std::size_t> lengths;
        std::size_t total_length = 0;
        for (const auto& [id, text] : docs) {
            if (id < 0 || (!ids_.empty() && id == ids_.back()))
                throw std::invalid_argument("Invalid or duplicate document ID");
            const auto doc = ids_.size();
            ids_.push_back(id);
            auto words = tokens(text);
            lengths.push_back(words.size());
            total_length += words.size();
            std::unordered_map<std::string, Score> frequency;
            for (const auto& word : words) ++frequency[word];
            for (const auto& [word, tf] : frequency)
                terms_[word].postings.push_back({doc, tf});
        }
        const double mean_length = static_cast<double>(total_length) / docs.size();
        const auto blocks = (docs.size() + block_size - 1) / block_size;
        constexpr double k1 = 1.2, b = 0.75;
        for (auto& [word, term] : terms_) {
            auto df = term.postings.size();
            double idf = std::log1p((docs.size() - df + 0.5) / (df + 0.5));
            for (auto& posting : term.postings) {
                double tf = static_cast<double>(posting.impact);
                double norm = 1 - b + b * lengths[posting.doc] / mean_length;
                double impact = 1e6 * idf * tf * (k1 + 1) / (tf + k1 * norm);
                posting.impact = static_cast<Score>(std::floor(impact + 0.5));
                term.upper = std::max(term.upper, posting.impact);
            }
            // DF above counts the complete corpus. A rounded zero impact can
            // then be discarded because this engine retains strictly positive hits.
            term.postings.erase(std::remove_if(term.postings.begin(), term.postings.end(),
                [](const Posting& p) { return p.impact == 0; }), term.postings.end());
            if (has_block_bounds_)
                term.build_bounds(block_size, blocks, layout == BoundLayout::adaptive);
        }
    }

    BoundStorage storage() const {
        BoundStorage s;
        s.terms = terms_.size();
        s.blocks = (ids_.size() + block_size - 1) / block_size;
        for (const auto& entry : terms_) {
            const auto& term = entry.second;
            s.sparse_terms += has_block_bounds_ && term.block_upper.empty();
            s.dense_slots += term.block_upper.size();
            s.sparse_pairs += term.sparse_upper.size();
        }
        return s;
    }

    Query prepare(const std::string& text) const {
        Query query;
        std::unordered_set<const Term*> seen;
        for (const auto& word : tokens(text)) {
            auto found = terms_.find(word);
            if (found != terms_.end() && !found->second.postings.empty() &&
                seen.insert(&found->second).second)
                query.push_back(&found->second);
        }
        return query;
    }

    Result exhaustive(const Query& query, std::size_t k) const {
        Work work;
        TopK top(k);
        std::unordered_map<std::size_t, Score> scores;
        for (const auto* term : query) {
            for (const auto& p : term->postings) {
                scores[p.doc] += p.impact;
                ++work.posting_scores_added;
            }
        }
        work.candidates_scored = scores.size();
        for (const auto& [doc, score] : scores) top.offer({ids_[doc], score});
        return {top.sorted(), work};
    }

    Result dense(const Query& query, std::size_t k) const {
        Work work;
        TopK top(k);
        std::vector<Score> scores(ids_.size(), 0);
        for (const auto* term : query) {
            for (const auto& p : term->postings) {
                scores[p.doc] += p.impact;
                ++work.posting_scores_added;
            }
        }
        for (std::size_t doc = 0; doc < scores.size(); ++doc) {
            if (scores[doc] > 0) {
                ++work.candidates_scored;
                top.offer({ids_[doc], scores[doc]});
            }
        }
        return {top.sorted(), work};
    }

    Result wand(const Query& query, std::size_t k) const {
        TopK top(k);
        Work work;
        std::vector<Cursor> cursors;
        for (const auto* term : query) cursors.push_back({term, 0});
        while (!cursors.empty()) {
            std::stable_sort(cursors.begin(), cursors.end(),
                [](const Cursor& a, const Cursor& b) { return a.doc() < b.doc(); });
            Score bound = 0;
            std::size_t pivot = 0;
            for (; pivot < cursors.size(); ++pivot) {
                bound += cursors[pivot].term->upper;
                ++work.bound_checks;
                // A tie can affect the secondary document-ID ordering.
                if (bound >= top.threshold()) break;
            }
            if (pivot == cursors.size()) break;
            const auto target = cursors[pivot].doc();
            if (cursors.front().doc() == target) {
                Score score = 0;
                for (auto& cursor : cursors) {
                    if (cursor.doc() != target) break;
                    score += cursor.term->postings[cursor.at++].impact;
                    ++work.posting_scores_added;
                }
                ++work.candidates_scored;
                top.offer({ids_[target], score});
            } else {
                // For every document before the pivot, only the prefix of
                // cursors could match and their summed bound was too small.
                for (auto& cursor : cursors) {
                    if (cursor.doc() >= target) break;
                    cursor.seek(target);
                    ++work.seek_calls;
                }
            }
            cursors.erase(std::remove_if(cursors.begin(), cursors.end(),
                [](const Cursor& c) { return c.at == c.term->postings.size(); }), cursors.end());
        }
        return {top.sorted(), work};
    }

private:
    Score block_bound(const Query& query, std::size_t block, Work& work) const {
        Score bound = 0;
        ++work.blocks_checked;
        for (const auto* term : query) {
            bound += term->bound(block);
            ++work.bound_checks;
        }
        return bound;
    }

    void score_block(const Query& query, std::size_t block, TopK& top, Work& work) const {
        const auto lo = block * block_size;
        const auto end = std::min(lo + block_size, ids_.size());
        std::array<Score, block_size> scores{};
        std::array<bool, block_size> matches{};
        for (const auto* term : query) {
            if (!term->bound(block)) continue;
            ++work.seek_calls;
            auto it = std::lower_bound(term->postings.begin(), term->postings.end(), lo,
                [](const Posting& p, std::size_t d) { return p.doc < d; });
            for (; it != term->postings.end() && it->doc < end; ++it) {
                const auto offset = it->doc - lo;
                scores[offset] += it->impact;
                matches[offset] = true;
                ++work.posting_scores_added;
            }
        }
        for (std::size_t offset = 0; offset < end - lo; ++offset) {
            if (matches[offset]) {
                ++work.candidates_scored;
                top.offer({ids_[lo + offset], scores[offset]});
            }
        }
    }

public:
    Result block_search(const Query& query, std::size_t k, bool best_first) const {
        if (!has_block_bounds_)
            throw std::logic_error("Block search requires block bounds at construction");
        Work work;
        TopK top(k);
        if (query.empty()) return {{}, work};
        const auto n = (ids_.size() + block_size - 1) / block_size;
        if (best_first) {
            struct Entry { Score bound; std::size_t block; };
            std::vector<Entry> order;
            order.reserve(n);
            for (std::size_t block = 0; block < n; ++block)
                order.push_back({block_bound(query, block, work), block});
            std::sort(order.begin(), order.end(), [](const Entry& a, const Entry& b) {
                return a.bound != b.bound ? a.bound > b.bound : a.block < b.block;
            });
            for (std::size_t i = 0; i < n; ++i) {
                if (order[i].bound < top.threshold()) {
                    work.blocks_skipped += n - i;
                    break;
                }
                score_block(query, order[i].block, top, work);
            }
        } else {
            for (std::size_t block = 0; block < n; ++block) {
                if (block_bound(query, block, work) < top.threshold()) ++work.blocks_skipped;
                else score_block(query, block, top, work);
            }
        }
        return {top.sorted(), work};
    }

    Result block_max(const Query& query, std::size_t k) const {
        return block_search(query, k, false);
    }

    Result best_first(const Query& query, std::size_t k) const {
        return block_search(query, k, true);
    }
};

} // namespace retrieval
