#include "engine.hpp"
#include <iostream>
#include <map>

int main(int argc, char** argv) {
    try {
        const std::string usage =
            "Usage: retrieve --docs docs.tsv --queries queries.tsv --k 10 "
            "--rankings rankings.tsv --work work.tsv";
        if (argc != 11) throw std::invalid_argument(usage);
        std::map<std::string, std::string> args;
        for (int i = 1; i < argc; i += 2) {
            if (!args.emplace(argv[i], argv[i + 1]).second) throw std::invalid_argument(usage);
        }
        for (const auto* key : {"--docs", "--queries", "--k", "--rankings", "--work"}) {
            if (!args.count(key)) throw std::invalid_argument(usage);
        }
        std::size_t k = 0;
        const auto& kstr = args.at("--k");
        auto parsed = std::from_chars(kstr.data(), kstr.data() + kstr.size(), k);
        if (parsed.ec != std::errc{} || parsed.ptr != kstr.data() + kstr.size() || !k)
            throw std::invalid_argument("k must be a positive integer");

        const retrieval::Index index(retrieval::read_tsv(args.at("--docs")));
        const auto queries = retrieval::read_tsv(args.at("--queries"));
        std::ofstream rankings(args.at("--rankings"));
        std::ofstream work(args.at("--work"));
        if (!rankings || !work) throw std::runtime_error("Cannot open output files");
        rankings << "query_id\tmethod\tk\trank\tdoc_id\tscore\n";
        work << "query_id\tmethod\tk\treturned\tcandidates_scored\tposting_scores_added"
                "\tbound_checks\tseek_calls\tblocks_checked\tblocks_skipped\n";
        for (const auto& record : queries) {
            const auto id = record.first;
            const auto query = index.prepare(record.second);
            auto output = [&](const char* name, const retrieval::Result& r) {
                for (std::size_t i = 0; i < r.hits.size(); ++i) {
                    rankings << id << '\t' << name << '\t' << k << '\t' << i + 1 << '\t'
                             << r.hits[i].doc_id << '\t' << r.hits[i].score << '\n';
                }
                const auto& w = r.work;
                work << id << '\t' << name << '\t' << k << '\t' << r.hits.size() << '\t'
                     << w.candidates_scored << '\t' << w.posting_scores_added << '\t'
                     << w.bound_checks << '\t' << w.seek_calls << '\t'
                     << w.blocks_checked << '\t' << w.blocks_skipped << '\n';
            };
            output("exhaustive", index.exhaustive(query, k));
            output("dense", index.dense(query, k));
            output("wand", index.wand(query, k));
            output("block_max", index.block_max(query, k));
        }
        rankings.close();
        work.close();
        if (!rankings || !work) throw std::runtime_error("Failed to finish writing outputs");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
