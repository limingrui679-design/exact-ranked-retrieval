#include "engine.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using Clock = std::chrono::steady_clock;

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: timing corpus.tsv queries.tsv times.tsv\n";
        return 2;
    }
    try {
        retrieval::Index index(retrieval::read_tsv(argv[1]));
        const auto queries = retrieval::read_tsv(argv[2]);
        using Query = decltype(index.prepare(std::string{}));
        std::vector<Query> prepared;
        for (const auto& record : queries) prepared.push_back(index.prepare(record.second));

        constexpr std::size_t repeats = 12;
        constexpr std::array<const char*, 5> names = {"exhaustive", "dense", "wand", "block_max", "best_first"};
        using Samples = std::array<std::array<std::int64_t, repeats>, names.size()>;
        std::vector<Samples> times(queries.size());
        std::uint64_t checksum = 0;
        // A full warm-up pass touches each method and query before timing starts.
        for (int pass = -1; pass < static_cast<int>(repeats); ++pass) {
            for (std::size_t q = 0; q < queries.size(); ++q) {
                for (std::size_t order = 0; order < names.size(); ++order) {
                    const std::size_t method = (q + pass + 1 + order) % names.size();
                    const auto start = Clock::now();
                    auto result = method == 0 ? index.exhaustive(prepared[q], 10)
                                : method == 1 ? index.dense(prepared[q], 10)
                                : method == 2 ? index.wand(prepared[q], 10)
                                              : method == 3 ? index.block_max(prepared[q], 10)
                                              : index.best_first(prepared[q], 10);
                    const auto end = Clock::now();
                    if (pass >= 0) {
                        times[q][method][pass] = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
                    }
                    // Consume the actual returned ranks outside the timing interval.
                    for (const auto& hit : result.hits)
                        checksum += static_cast<std::uint64_t>(hit.score) ^ static_cast<std::uint64_t>(hit.doc_id);
                }
            }
        }
        std::ofstream out(argv[3]);
        if (!out) throw std::runtime_error("Could not open timing output");
        out << "query_id\tmethod\tmedian_ns\trepetitions\n";
        for (std::size_t q = 0; q < queries.size(); ++q) {
            for (std::size_t m = 0; m < names.size(); ++m) {
                auto samples = times[q][m];
                std::sort(samples.begin(), samples.end());
                const auto median = (samples[repeats / 2 - 1] + samples[repeats / 2]) / 2;
                out << queries[q].first << '\t' << names[m] << '\t' << median << '\t' << repeats << '\n';
            }
        }
        if (!out) throw std::runtime_error("Timing output write failed");
        std::cout << queries.size() << " timed queries, checksum " << checksum << '\n';
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
