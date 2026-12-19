#include "engine.hpp"
#include <iostream>
#include <map>

using SearchMethod = retrieval::Result (retrieval::Index::*)(const retrieval::Query&, std::size_t) const;
const std::map<std::string, SearchMethod> methods = {
    {"best_first", &retrieval::Index::best_first},
    {"dense", &retrieval::Index::dense},
    {"exhaustive", &retrieval::Index::exhaustive},
    {"wand", &retrieval::Index::wand},
    {"block_max", &retrieval::Index::block_max},
};

// The public search client sends one normalized query per line. An empty output
// line terminates each result set, including a query with zero matching papers.
int serve(const std::string& corpus, const std::string& method, std::size_t k) {
    auto it = methods.find(method);
    if (it == methods.end()) throw std::invalid_argument("Unknown search method: " + method);
    const retrieval::Index index(retrieval::read_tsv(corpus), method == "block_max" || method == "best_first");
    std::string line;
    while (std::getline(std::cin, line)) {
        const auto result = (index.*it->second)(index.prepare(line), k);
        for (const auto& hit : result.hits)
            std::cout << hit.doc_id << '\t' << hit.score << '\n';
        std::cout << '\n' << std::flush;
        if (!std::cout) throw std::runtime_error("Failed to write search results");
    }
    return std::cin.bad() ? 1 : 0;
}

int main(int argc, char** argv) {
    try {
        const std::string usage =
            "Usage: retrieve --docs docs.tsv --queries queries.tsv --k 10 "
            "--rankings rankings.tsv --work work.tsv [--storage storage.tsv]\n"
            "Or: retrieve --docs docs.tsv --serve dense --k 10";
        if (argc != 11 && argc != 7 && argc != 13) throw std::invalid_argument(usage);
        std::map<std::string, std::string> args;
        for (int i = 1; i < argc; i += 2) {
            if (!args.emplace(argv[i], argv[i + 1]).second) throw std::invalid_argument(usage);
        }
        for (const auto* key : {"--docs", "--k"}) {
            if (!args.count(key)) throw std::invalid_argument(usage);
        }
        std::size_t k = 0;
        const auto& kstr = args.at("--k");
        auto parsed = std::from_chars(kstr.data(), kstr.data() + kstr.size(), k);
        if (parsed.ec != std::errc{} || parsed.ptr != kstr.data() + kstr.size() || !k)
            throw std::invalid_argument("k must be a positive integer");
        if (args.count("--serve")) {
            if (argc != 7) throw std::invalid_argument(usage);
            return serve(args.at("--docs"), args.at("--serve"), k);
        }
        for (const auto* key : {"--queries", "--rankings", "--work"})
            if (!args.count(key)) throw std::invalid_argument(usage);

        if (argc == 13 && !args.count("--storage")) throw std::invalid_argument(usage);
        const retrieval::Index index(retrieval::read_tsv(args.at("--docs")));
        if (args.count("--storage")) {
            const auto s = index.storage();
            std::ofstream storage(args.at("--storage"));
            storage << "terms\tblocks\tsparse_terms\tdense_slots\tsparse_pairs\tpayload_bytes\tdense_bytes\n"
                    << s.terms << '\t' << s.blocks << '\t' << s.sparse_terms << '\t'
                    << s.dense_slots << '\t' << s.sparse_pairs << '\t' << s.payload_bytes()
                    << '\t' << s.dense_bytes() << '\n';
            storage.close();
            if (!storage) throw std::runtime_error("Cannot write bound storage summary");
        }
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
            output("best_first", index.best_first(query, k));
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
