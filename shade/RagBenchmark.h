#pragma once

#include <algorithm>
#include <future>
#include <random>

namespace {

std::vector<std::string> loadRagTokens(const std::string& path)
{
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot read token file " + path);
    std::vector<std::string> tokens;
    for (std::string token; std::getline(input, token);) {
        rag::validateToken(token);
        tokens.push_back(token);
    }
    if (tokens.empty()) throw std::runtime_error("Token file is empty: " + path);
    return tokens;
}

std::vector<block> shadeRagKeys(const std::vector<std::string>& tokens)
{
    std::vector<block> keys;
    keys.reserve(tokens.size());
    for (const auto& token : tokens) {
        auto bytes = rag::decodeHex(token);
        keys.push_back(oc::toBlock(bytes.data()));
    }
    return keys;
}

std::array<cp::AsioSocket, 2> ragLoopbackPair()
{
    using boost::asio::ip::tcp;
    auto& context = cp::global_io_context();
    tcp::acceptor listener(context, tcp::endpoint(boost::asio::ip::address_v4::loopback(), 0));
    tcp::socket contributor(context), aggregator(context);
    contributor.connect(listener.local_endpoint());
    listener.accept(aggregator);
    return {cp::AsioSocket(std::move(aggregator)), cp::AsioSocket(std::move(contributor))};
}

template<class T>
std::vector<T> transferRagBuffer(cp::AsioSocket& sender, cp::AsioSocket& receiver, std::vector<T> input)
{
    std::vector<T> output(input.size());
    auto result = macoro::sync_wait(macoro::when_all_ready(
        sender.send(std::move(input)), receiver.recv(output)));
    std::get<0>(result).result();
    std::get<1>(result).result();
    return output;
}

rag::Bytes maskRagRecord(const rag::Bytes& record, block key)
{
    rag::Bytes masked(record.size());
    PRNG stream(key);
    stream.get<u8>(masked);
    for (std::size_t i = 0; i < record.size(); ++i) masked[i] ^= record[i];
    return masked;
}

template<class Function>
void forEachRagRow(u64 rows, u64 workers, const Function& run)
{
    workers = std::min(workers, rows);
    if (workers == 0) return;

    auto runWorker = [&](u64 worker) {
        const u64 begin = rows * worker / workers;
        const u64 end = rows * (worker + 1) / workers;
        for (u64 i = begin; i < end; ++i) run(i);
    };

    std::vector<std::future<void>> jobs;
    jobs.reserve(workers - 1);
    for (u64 worker = 1; worker < workers; ++worker) {
        jobs.push_back(std::async(std::launch::async, runWorker, worker));
    }
    runWorker(0);
    for (auto& job : jobs) job.get();
}

template<class Function>
void forEachRandomizedRagRow(u64 rows, u64 workers, PRNG& prng, const Function& run)
{
    // Draw one fresh randomizer per row in input order before starting the workers.
    std::vector<block> randomizers(rows);
    for (auto& randomizer : randomizers) randomizer = prng.get<block>();
    forEachRagRow(rows, workers, [&](u64 i) { run(i, blockToInt(randomizers[i])); });
}

void runShadeRag(oc::CLP& cmd, u64 workers)
{
    auto sockets = ragLoopbackPair();
    auto started = Clock::now();
    auto repositoryTokens = loadRagTokens(cmd.get<std::string>("repository"));
    auto repository = shadeRagKeys(repositoryTokens);
    auto contributorTokens = loadRagTokens(cmd.get<std::string>("contributor"));
    auto contributor = shadeRagKeys(contributorTokens);
    const auto payloads = rag::loadPayloads(cmd.get<std::string>("payloads"));
    if (payloads.records.size() != contributor.size()) {
        throw std::runtime_error("Contributor tokens and record payloads must have the same size");
    }

    std::random_device random;
    auto next64 = [&] { return (u64(random()) << 32) | u64(random()); };
    PRNG prng(block(next64(), next64()));
    EgSecretKey sk{randomScalar(prng)};
    EgPublicKey pk{modPow(5, sk.sk)};
    auto sentinel = blockToInt(prng.get());
    u64 rho = static_cast<u64>(std::ceil(1.27 * contributor.size()));
    PaxosParam pp(repository.size(), 3, 40, PaxosParam::GF128);
    Paxos<u64> paxos;
    auto hashSeed = prng.get<block>();
    paxos.init(repository.size(), pp, hashSeed);
    oc::Matrix<block> encodedValues(repository.size(), 2), dictionary(pp.size(), 2);
    forEachRandomizedRagRow(repository.size(), workers, prng, [&](u64 i, const cpp_int& r) {
        const auto ciphertext = encPlain(pk, sentinel, r);
        encodedValues(i, 0) = ciphertext.c0;
        encodedValues(i, 1) = ciphertext.c1;
    });
    paxos.setInput(repository);
    paxos.template encode<block>(encodedValues, dictionary, &prng);

    std::vector<block> setup(dictionary.data(), dictionary.data() + pp.size() * 2);
    setup.push_back(intToBlock(pk.pk));
    setup.push_back(intToBlock(sentinel));
    setup.push_back(hashSeed);
    auto receivedSetup = transferRagBuffer(sockets[0], sockets[1], std::move(setup));
    auto setupBytes = sockets[0].bytesSent() + sockets[1].bytesSent();
    EgPublicKey contributorPk{blockToInt(receivedSetup[pp.size() * 2])};
    auto contributorSentinel = blockToInt(receivedSetup[pp.size() * 2 + 1]);
    Paxos<u64> contributorPaxos;
    contributorPaxos.init(repository.size(), pp, receivedSetup.back());
    oc::Matrix<block> contributorDictionary(pp.size(), 2);
    std::copy_n(receivedSetup.begin(), pp.size() * 2, contributorDictionary.data());
    auto setupEnd = Clock::now();

    std::vector<u64> indexes;
    auto queries = cuckooPermutedKeys(contributor, rho, prng, &indexes);
    oc::Matrix<block> decoded(rho, 2);
    contributorPaxos.template decode<block>(queries, decoded, contributorDictionary);
    std::vector<block> returned(rho * 2);
    forEachRandomizedRagRow(rho, workers, prng, [&](u64 i, const cpp_int& r) {
        const auto ciphertext = indexes[i] == contributor.size()
            ? encPlain(contributorPk, contributorSentinel, r)
            : reRand(contributorPk, {decoded(i, 0), decoded(i, 1)}, r);
        returned[2 * i] = ciphertext.c0;
        returned[2 * i + 1] = ciphertext.c1;
    });
    auto receivedCiphertexts = transferRagBuffer(sockets[1], sockets[0], std::move(returned));
    std::vector<u8> unmatched(rho);
    forEachRagRow(rho, workers, [&](u64 i) {
        unmatched[i] = !decryptMatches(sk, sentinel, {receivedCiphertexts[2 * i], receivedCiphertexts[2 * i + 1]});
    });
    oc::BitVector choices(rho);
    std::vector<std::array<block, 2>> keys(rho);
    std::vector<block> receivedKeys(rho);
    for (u64 i = 0; i < rho; ++i) {
        choices[i] = unmatched[i];
    }

    oc::SimplestOT sender;
    oc::SimplestOT receiver;
    PRNG senderPrng(prng.get());
    PRNG receiverPrng(prng.get());
    auto result = macoro::sync_wait(macoro::when_all_ready(
        sender.send(keys, senderPrng, sockets[1]), receiver.receive(choices, receivedKeys, receiverPrng, sockets[0])));
    std::get<0>(result).result();
    std::get<1>(result).result();
    const rag::Bytes empty(payloads.width);
    rag::Bytes maskedRecords(rho * payloads.width);
    forEachRagRow(rho, workers, [&](u64 i) {
        const auto& record = indexes[i] == contributor.size()
            ? empty : payloads.records.at(contributorTokens[indexes[i]]);
        const auto encrypted = maskRagRecord(record, keys[i][1]);
        std::copy(encrypted.begin(), encrypted.end(), maskedRecords.begin() + i * payloads.width);
    });
    auto receivedRecords = transferRagBuffer(sockets[1], sockets[0], std::move(maskedRecords));

    std::ofstream output(cmd.get<std::string>("output"));
    if (!output) throw std::runtime_error("Cannot open RAG output file");
    for (u64 i = 0; i < rho; ++i) {
        if (!choices[i]) continue;
        auto start = receivedRecords.begin() + i * payloads.width;
        auto plaintext = maskRagRecord(rag::Bytes(start, start + payloads.width), receivedKeys[i]);
        rag::writeRecord(output, plaintext);
    }
    output.close();
    if (!output) throw std::runtime_error("Cannot write RAG output file");

    auto finished = Clock::now();
    auto totalBytes = sockets[0].bytesSent() + sockets[1].bytesSent();
    std::cout << "RAG_SHADE_WORKERS " << workers << '\n';
    std::cout << "RAG_SHADE " << secondsSince(started, setupEnd) << ' '
              << secondsSince(setupEnd, finished) << ' ' << setupBytes << ' '
              << totalBytes - setupBytes << std::endl;
}

} // namespace
