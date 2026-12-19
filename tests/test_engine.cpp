#include "../src/engine.hpp"

#include <iostream>
#include <random>

using retrieval::Hit;
using retrieval::Index;
using retrieval::Query;
using retrieval::Record;
using retrieval::Result;

void require(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}

void same(const std::vector<Hit>& a, const std::vector<Hit>& b) {
    require(a.size() == b.size(), "different hit counts");
    for (std::size_t i = 0; i < a.size(); ++i) {
        require(a[i].score == b[i].score && a[i].doc_id == b[i].doc_id, "different ranked hit");
        require(a[i].score > 0, "non-positive ranked hit");
        if (i) require(retrieval::Better{}(a[i-1], a[i]), "invalid ranking order");
    }
}

void compare(const Index& index, const Query& query, std::size_t k) {
    const auto reference = index.exhaustive(query, k);
    for (const auto& result : {index.dense(query,k), index.wand(query,k), index.block_max(query,k), index.best_first(query,k)}) {
        same(reference.hits, result.hits);
        require(result.work.candidates_scored <= reference.work.candidates_scored,
                "extra candidate");
        require(result.work.posting_scores_added <= reference.work.posting_scores_added,
                "extra posting addition");
    }
}

void boundaries() {
    // All document lengths are equal. "a" has tf=2 in doc 90; "b" has
    // tf=1 in doc 2. Verify rounding of EACH impact before summing.
    Index fixed({{90, "A a"}, {2, "a b"}, {17, "b b"}});
    auto ranked = fixed.exhaustive(fixed.prepare("a a B no_such_term"), 8);
    const auto one = static_cast<retrieval::Score>(std::floor(1e6 * std::log1p(1.5/2.5) + 0.5));
    const auto two = static_cast<retrieval::Score>(std::floor(1e6 * std::log1p(1.5/2.5) * 4.4/3.2 + 0.5));
    same(ranked.hits, {{2, 2*one}, {17, two}, {90, two}});
    compare(fixed, fixed.prepare("A a b b unmatched"), 100);
    compare(fixed, fixed.prepare(""), 1);
    compare(fixed, fixed.prepare("not-a-known-token"), 100);
    Index empty_docs({{1, ""},{9, ""}});
    compare(empty_docs, empty_docs.prepare("x"), 2);

    std::vector<Record> tied;
    for (int i = 129; i >= 0; --i) tied.emplace_back(7*i + 3, "t");
    Index index(tied);
    auto query = index.prepare("t");
    auto a = index.wand(query, 1);
    auto b = index.block_max(query, 1);
    compare(index, query, 1);
    require(a.hits.front().doc_id == 3, "wrong tie-break");
    require(a.work.candidates_scored == 130, "equal WAND bound pruned");
    require(b.work.blocks_checked == 3 && !b.work.blocks_skipped, "equal block bound pruned");
    require(b.work.candidates_scored == 130, "block position mapped to a raw document ID");
}

void actual_skips() {
    // A high-scoring early match makes many subsequently seen common-term
    // documents safely skippable; rare and common lists meet again at the end.
    std::vector<Record> corpus;
    for (int i = 0; i < 257; ++i) {
        std::string text = "common";
        if (i == 0 || i == 256) text = "common rare rare important";
        corpus.emplace_back(997*i + 29, text);
    }
    Index index(corpus);
    auto query = index.prepare("important common rare");
    compare(index, query, 1);
    // Move the decisive term to the last block. Priority order raises the
    // heap threshold before the ordinary ID-order scan reaches the winner.
    corpus[0].second = "common";
    Index last(corpus);
    auto delayed = last.prepare("common important");
    auto priority = last.best_first(delayed, 1);
    same(priority.hits, last.exhaustive(delayed, 1).hits);
    require(priority.work.blocks_skipped > last.block_max(delayed, 1).work.blocks_skipped,
            "priority ordering failed to skip low-bound prefix");
    auto w = index.wand(query, 1);
    auto b = index.block_max(query, 1);
    require(w.work.seek_calls > 0 && w.work.posting_scores_added < 100, "WAND missed long skip");
    require(b.work.blocks_skipped == 3, "wrong number of block skips");
}

void random_corpora() {
    std::mt19937 rng(749721);
    for (unsigned sample = 0; sample < 45; ++sample) {
        std::vector<Record> corpus;
        unsigned size = 1 + rng() % 170;
        for (unsigned i = 0; i < size; ++i) {
            std::string text;
            unsigned length = rng() % 25;
            for (unsigned w = 0; w < length; ++w)
                text += std::to_string(rng() % 25) + " ";
            corpus.emplace_back(117 * i + sample, text);
        }
        std::shuffle(corpus.begin(), corpus.end(), rng);
        Index index(std::move(corpus));
        for (unsigned q = 0; q < 25; ++q) {
            std::string text;
            unsigned n = rng() % 15;
            for (unsigned j = 0; j < n; ++j) text += std::to_string(rng() % 34) + " ";
            auto query = index.prepare(text);
            for (unsigned k : {1, 3, 10, 100, 300}) compare(index, query, k);
        }
    }
}

void sparse_bounds() {
    std::mt19937 rng(3107);
    for (const int blocks : {3, 4, 7, 16, 53}) {
        std::vector<Record> docs;
        for (int i = 0; i < blocks * 64 - 11; ++i) {
            std::string text = "common";
            if (i / 64 < blocks/2) text += " half";
            if (i == 0 || i == 42 || i == 63 || i == blocks*64 - 12)
                text += i == 42 ? " edge edge edge" : " edge";
            text += " " + std::to_string(rng() % 500);
            docs.emplace_back(41 * i + 1, text);
        }
        std::shuffle(docs.begin(), docs.end(), rng);
        Index adapt(docs), dense(docs, true, retrieval::BoundLayout::dense);
        const auto stored = adapt.storage();
        require(stored.sparse_terms > 0 && stored.dense_slots > 0, "expected both layouts");
        require(stored.payload_bytes() < dense.storage().payload_bytes(), "no memory saving");
        require(stored.dense_bytes() == dense.storage().payload_bytes(), "wrong dense reference");
        std::string all = "common half edge";
        for (int j = 0; j < 500; ++j) all += " " + std::to_string(j);
        for (const auto* term : adapt.prepare(all)) {
            std::vector<retrieval::Score> expected(blocks);
            for (const auto& p : term->postings)
                expected[p.doc / 64] = std::max(expected[p.doc / 64], p.impact);
            const auto count = std::count_if(expected.begin(), expected.end(), [](auto x){ return x>0; });
            const bool sparse = count * sizeof(retrieval::Term::Occupied) <
                                expected.size() * sizeof(retrieval::Score);
            require(term->block_upper.empty() == sparse, "wrong layout at density boundary");
            for (std::size_t j = 0; j < expected.size(); ++j)
                require(expected[j] == term->bound(j), "bound differs from actual maximum");
        }
        for (int j = 0; j < 31; ++j) {
            auto text = std::to_string(rng()%500) + (j%2 ? " edge half" : " common edge");
            const auto a = adapt.prepare(text), b = dense.prepare(text);
            for (const auto k : {1,10,100}) {
                compare(adapt, a, k);
                for (const bool first : {false,true}) {
                    auto l = adapt.block_search(a, k, first), r = dense.block_search(b, k, first);
                    same(l.hits, r.hits);
                    require(l.work.blocks_skipped == r.work.blocks_skipped &&
                            l.work.posting_scores_added == r.work.posting_scores_added &&
                            l.work.bound_checks == r.work.bound_checks &&
                            l.work.candidates_scored == r.work.candidates_scored &&
                            l.work.blocks_checked == r.work.blocks_checked &&
                            l.work.seek_calls == r.work.seek_calls, "dense vs adaptive work");
                }
            }
        }
    }
}

void search_index_layouts() {
    std::vector<Record> docs{{7, "sleep memory"}, {12, "memory"}, {30, "sleep"}};
    Index complete(docs);
    Index compact(docs, false);
    require(compact.storage().payload_bytes() == 0, "lean index stores bounds");
    auto all = complete.prepare("memory sleep");
    auto lean = compact.prepare("memory sleep");
    for (const auto* term : lean) require(term->block_upper.empty(), "unused block bounds allocated");
    for (const auto* term : all) require(term->block_upper.size() == 1, "missing bounds");
    const auto expected = complete.exhaustive(all, 3).hits;
    same(compact.dense(lean, 3).hits, expected);
    same(compact.wand(lean, 3).hits, expected);
    same(compact.exhaustive(lean, 3).hits, expected);
    try {
        compact.block_max(lean, 3);
    } catch (const std::logic_error&) {
        return;
    }
    throw std::runtime_error("block-max query accepted an index without bounds");
}

int main() {
    try {
        boundaries();
        actual_skips();
        sparse_bounds();
        search_index_layouts();
        random_corpora();
        std::cout << "Boundary, admissible-pruning and 5,625 seeded random top-k comparisons passed.\n";
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
