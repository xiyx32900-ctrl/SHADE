#include <iostream>
#include <iomanip>
#include <vector>
#include <chrono>
#include <array>
#include <numeric>
#include <cstring>
#include <unordered_set>
#include "../apsu/rag_records.h"
#include <boost/multiprecision/cpp_int.hpp>
#ifndef SHADE_RAG_ONLY
#include <libOTe/Tools/LDPC/Mtx.h>
#include <libOTe/Tools/LDPC/Util.h>
#include <libOTe_Tests/Common.h>
#endif
#include <libOTe/Base/SimplestOT.h>
#include <coproto/Socket/AsioSocket.h>
#include <cryptoTools/Network/IOService.h>
#include <cryptoTools/Common/Defines.h>
#include <cryptoTools/Common/CLP.h>
#include <cryptoTools/Common/BitVector.h>
#include <cryptoTools/Crypto/PRNG.h>
#include <cryptoTools/Common/Timer.h>
#include <cryptoTools/Crypto/RandomOracle.h>
#include "Paxos.h"
#include "PaxosImpl.h"
#ifndef SHADE_RAG_ONLY
#include "SimpleIndex.h"
#include "RsPsi.h"
#include "RsOprf.h"
#endif
#include <libdivide.h>
using namespace oc;
using namespace volePSI;;
using namespace osuCrypto;
using namespace std;

namespace {

using Clock = std::chrono::high_resolution_clock;

double secondsSince(Clock::time_point begin, Clock::time_point end)
{
    return std::chrono::duration_cast<std::chrono::microseconds>(end - begin).count() / 1000000.0;
}

block hashBlock2(block a, block b)
{
    std::array<u8, 32> digest{};
    oc::RandomOracle ro(32);
    ro.Update(a);
    ro.Update(b);
    ro.Final(digest);
    return block(
        *reinterpret_cast<u64*>(digest.data()),
        *reinterpret_cast<u64*>(digest.data() + sizeof(u64)));
}

using boost::multiprecision::cpp_int;

const cpp_int& egPrime()
{
    static const cpp_int p = (cpp_int(1) << 127) - 1;
    return p;
}

cpp_int blockToInt(block b)
{
    cpp_int x = b.get<u64>(1);
    x <<= 64;
    x += b.get<u64>(0);
    x %= egPrime();
    if (x == 0)
        x = 1;
    return x;
}

block intToBlock(cpp_int x)
{
    x %= egPrime();
    u64 lo = static_cast<u64>(x & ((cpp_int(1) << 64) - 1));
    u64 hi = static_cast<u64>((x >> 64) & ((cpp_int(1) << 64) - 1));
    return block(hi, lo);
}

cpp_int randomScalar(PRNG& prng)
{
    return blockToInt(prng.get());
}

cpp_int modPow(cpp_int base, cpp_int exp)
{
    const auto& p = egPrime();
    cpp_int result = 1;
    base %= p;
    while (exp > 0)
    {
        if ((exp & 1) != 0)
            result = (result * base) % p;
        exp >>= 1;
        base = (base * base) % p;
    }
    return result;
}

cpp_int modInv(cpp_int x)
{
    return modPow(x, egPrime() - 2);
}

struct EgPublicKey
{
    cpp_int pk;
};

struct EgSecretKey
{
    cpp_int sk;
};

struct EgCiphertext
{
    block c0;
    block c1;
};

EgCiphertext encPlain(const EgPublicKey& pk, const cpp_int& msg, const cpp_int& r)
{
    const auto& p = egPrime();
    cpp_int c0 = modPow(5, r);
    cpp_int c1 = (msg * modPow(pk.pk, r)) % p;
    return { intToBlock(c0), intToBlock(c1) };
}

EgCiphertext encSentinel(const EgPublicKey& pk, const cpp_int& sentinel, PRNG& prng)
{
    return encPlain(pk, sentinel, randomScalar(prng));
}

EgCiphertext reRand(const EgPublicKey& pk, EgCiphertext c, const cpp_int& r)
{
    const auto& p = egPrime();
    cpp_int c0 = (blockToInt(c.c0) * modPow(5, r)) % p;
    cpp_int c1 = (blockToInt(c.c1) * modPow(pk.pk, r)) % p;
    return { intToBlock(c0), intToBlock(c1) };
}

EgCiphertext reRand(const EgPublicKey& pk, EgCiphertext c, PRNG& prng)
{
    return reRand(pk, c, randomScalar(prng));
}

cpp_int decrypt(const EgSecretKey& sk, const EgCiphertext& c)
{
    const auto& p = egPrime();
    cpp_int shared = modPow(blockToInt(c.c0), sk.sk);
    return (blockToInt(c.c1) * modInv(shared)) % p;
}

bool decryptMatches(const EgSecretKey& sk, cpp_int sentinel, const EgCiphertext& c)
{
    return decrypt(sk, c) == sentinel;
}

block makeKey(u64 domain, u64 idx)
{
    return hashBlock2(block(domain, idx), block(idx * 0x9E3779B97F4A7C15ull, domain ^ 0xD1B54A32D192ED03ull));
}

u64 hashToIndex(block key, u64 which, u64 mod, u64 salt = 0)
{
    auto h = hashBlock2(key, block(which ^ salt, mod));
    return h.get<u64>(0) % mod;
}

std::vector<block> makeLargeSet(u64 n)
{
    std::vector<block> out(n);
    for (u64 i = 0; i < n; ++i)
        out[i] = makeKey(0x4c41524745ull, i);
    return out;
}

std::vector<block> makeSmallSet(u64 m, u64 largeSize, double overlap)
{
    std::vector<block> out(m);
    u64 inter = std::min<u64>(m, static_cast<u64>(std::llround(m * overlap)));
    inter = std::min(inter, largeSize);
    for (u64 i = 0; i < inter; ++i)
        out[i] = makeKey(0x4c41524745ull, i);
    for (u64 i = inter; i < m; ++i)
        out[i] = makeKey(0x534d414c4cull, i);
    return out;
}

std::vector<block> cuckooPermutedKeys(const std::vector<block>& inputs, u64 rho, PRNG& prng,
                                     std::vector<u64>* permutedIndexes = nullptr)
{
    std::vector<block> table(rho, oc::ZeroBlock);
    std::vector<u8> used(rho, 0);
    std::vector<u64> indexes;
    if (permutedIndexes) indexes.assign(rho, inputs.size());
    constexpr u64 hashCount = 3;
    u64 nextFree = 0;
    for (u64 input = 0; input < inputs.size(); ++input)
    {
        auto x = inputs[input];
        bool placed = false;
        for (u64 h = 0; h < hashCount; ++h)
        {
            u64 pos = hashToIndex(x, h, rho);
            if (!used[pos])
            {
                table[pos] = x;
                used[pos] = 1;
                if (permutedIndexes) indexes[pos] = input;
                placed = true;
                break;
            }
        }
        if (!placed)
        {
            while (nextFree < rho && used[nextFree])
                ++nextFree;
            if (nextFree == rho)
            {
                throw std::runtime_error("cuckoo fallback failed; increase epsilon");
            }
            table[nextFree] = x;
            used[nextFree] = 1;
            if (permutedIndexes) indexes[nextFree] = input;
        }
    }

    for (u64 i = 0; i < rho; ++i)
        if (!used[i])
            table[i] = makeKey(0x44554d4d59ull, i);

    std::vector<u64> perm(rho);
    std::iota(perm.begin(), perm.end(), 0);
    for (u64 i = rho; i > 1; --i)
        std::swap(perm[i - 1], perm[prng.get<u64>() % i]);

    std::vector<block> out(rho);
    if (permutedIndexes) permutedIndexes->resize(rho);
    for (u64 i = 0; i < rho; ++i)
    {
        out[i] = table[perm[i]];
        if (permutedIndexes) (*permutedIndexes)[i] = indexes[perm[i]];
    }
    return out;
}

struct OtStats
{
    double seconds = 0;
    u64 senderBytes = 0;
    u64 receiverBytes = 0;
};

OtStats runRetrievalOt(const std::vector<u8>& choices, PRNG& prng)
{
    auto sockets = cp::LocalAsyncSocket::makePair();
    oc::SimplestOT sender;
    oc::SimplestOT receiver;
    oc::BitVector choiceBits(choices.size());
    for (u64 i = 0; i < choices.size(); ++i)
        choiceBits[i] = choices[i] ? 1 : 0;

    std::vector<std::array<block, 2>> sendMsgs(choices.size());
    std::vector<block> recvMsgs(choices.size());
    for (auto& m : sendMsgs)
    {
        m[0] = prng.get();
        m[1] = prng.get();
    }

    auto begin = Clock::now();
    auto sendTask = sender.send(sendMsgs, prng, sockets[0]);
    auto recvTask = receiver.receive(choiceBits, recvMsgs, prng, sockets[1]);
    auto results = macoro::sync_wait(macoro::when_all_ready(std::move(sendTask), std::move(recvTask)));
    std::get<0>(results).result();
    std::get<1>(results).result();
    auto end = Clock::now();

    return { secondsSince(begin, end), sockets[0].bytesSent(), sockets[1].bytesSent() };
}

void perfShadeFull(oc::CLP& cmd)
{
    auto largeSize = 1ull << cmd.getOr("ln", cmd.getOr("l", 11));
    auto smallSize = 1ull << cmd.getOr("sn", cmd.getOr("s", 10));
    auto t = cmd.getOr("t", 1ull);
    auto nt = cmd.getOr("nt", 1ull);
    auto epsilon = cmd.getOr<double>("eps", 0.27);
    auto overlap = cmd.getOr<double>("overlap", 0.0);
    auto bandwidthBps = cmd.getOr<double>("bw", 10000000000.0);

    PRNG prng(block(0x12345678, largeSize ^ smallSize));
    EgSecretKey sk{ randomScalar(prng) };
    EgPublicKey pk{ modPow(5, sk.sk) };
    cpp_int sentinel = blockToInt(prng.get());

    std::cout << "SHADE full benchmark"
              << " small=" << smallSize
              << " large=" << largeSize
              << " rho=" << static_cast<u64>(std::ceil((1.0 + epsilon) * smallSize))
              << " overlap=" << overlap
              << " trials=" << t
              << std::endl;
    std::cout << "trial,large_exp,small_exp,rho,offline_cpu_s,setup_bytes,setup_tx_s,cuckoo_perm_s,decode_s,rerand_s,decrypt_match_s,ot_s,ot_bytes,total_comm_bytes,total_cpu_s,total_wall_with_tx_s,match_count,retrieve_count" << std::endl;

    for (u64 trial = 0; trial < t; ++trial)
    {
        auto L = makeLargeSet(largeSize);
        auto S = makeSmallSet(smallSize, largeSize, overlap);
        u64 rho = static_cast<u64>(std::ceil((1.0 + epsilon) * smallSize));

        auto offlineBegin = Clock::now();
        PaxosParam pp(largeSize, 3, 40, PaxosParam::GF128);
        Paxos<u64> paxos;
        paxos.init(largeSize, pp, block(trial, trial + 1));
        oc::Matrix<block> vals(largeSize, 2);
        oc::Matrix<block> D(pp.size(), 2);
        for (u64 i = 0; i < largeSize; ++i)
        {
            auto c = encSentinel(pk, sentinel, prng);
            vals(i, 0) = c.c0;
            vals(i, 1) = c.c1;
        }
        paxos.setInput(L);
        paxos.template encode<block>(vals, D, &prng);
        auto offlineEnd = Clock::now();

        auto cuckooBegin = Clock::now();
        auto queryKeys = cuckooPermutedKeys(S, rho, prng);
        auto cuckooEnd = Clock::now();

        auto decodeBegin = Clock::now();
        oc::Matrix<block> decoded(rho, 2);
        paxos.template decode<block>(queryKeys, decoded, D);
        auto decodeEnd = Clock::now();

        auto rerandBegin = Clock::now();
        std::vector<EgCiphertext> returned(rho);
        for (u64 i = 0; i < rho; ++i)
            returned[i] = reRand(pk, { decoded(i, 0), decoded(i, 1) }, prng);
        auto rerandEnd = Clock::now();

        auto matchBegin = Clock::now();
        std::vector<u8> choices(rho);
        u64 matchCount = 0;
        for (u64 i = 0; i < rho; ++i)
        {
            bool match = decryptMatches(sk, sentinel, returned[i]);
            choices[i] = match ? 0 : 1;
            matchCount += match ? 1 : 0;
        }
        auto matchEnd = Clock::now();

        auto ot = runRetrievalOt(choices, prng);
        u64 setupBytes = pp.size() * 2 * sizeof(block);
        u64 onlineCipherBytes = rho * 2 * sizeof(block);
        u64 totalComm = setupBytes + onlineCipherBytes + ot.senderBytes + ot.receiverBytes;
        double setupTx = setupBytes * 8.0 / bandwidthBps;
        double offlineCpu = secondsSince(offlineBegin, offlineEnd);
        double cuckooSec = secondsSince(cuckooBegin, cuckooEnd);
        double decodeSec = secondsSince(decodeBegin, decodeEnd);
        double rerandSec = secondsSince(rerandBegin, rerandEnd);
        double matchSec = secondsSince(matchBegin, matchEnd);
        double totalCpu = offlineCpu + cuckooSec + decodeSec + rerandSec + matchSec + ot.seconds;
        double totalWithTx = totalCpu + setupTx;
        u64 retrieveCount = std::accumulate(choices.begin(), choices.end(), u64{0});

        std::cout << trial << ","
                  << oc::log2ceil(largeSize) << ","
                  << oc::log2ceil(smallSize) << ","
                  << rho << ","
                  << offlineCpu << ","
                  << setupBytes << ","
                  << setupTx << ","
                  << cuckooSec << ","
                  << decodeSec << ","
                  << rerandSec << ","
                  << matchSec << ","
                  << ot.seconds << ","
                  << (ot.senderBytes + ot.receiverBytes) << ","
                  << totalComm << ","
                  << totalCpu << ","
                  << totalWithTx << ","
                  << matchCount << ","
                  << retrieveCount
                  << std::endl;
    }
}

}


#ifndef SHADE_RAG_ONLY
void testGen(oc::CLP& cmd)
{
	auto n = cmd.getOr("n", 1ull << cmd.getOr("nn", 10));
	auto t = cmd.getOr("t", 1ull);
	std::vector<block> key(n);
	PRNG prng(ZeroBlock);
	Timer timer;
	auto start = timer.setTimePoint("start");
	auto end = start;
	for (u64 i = 0; i < t; ++i){
		prng.get<block>(key);
		end = timer.setTimePoint("d" + std::to_string(i));
	}
	
	//std::cout << timer << std::endl;
	auto tt = std::chrono::duration_cast<std::chrono::microseconds>(end - start).count() / double(1000);
	std::cout << "total " << tt << "ms"<< std::endl;
}

void testAdd(oc::CLP& cmd)
{
	auto n = cmd.getOr("n", 1ull << cmd.getOr("nn", 10));
	auto t = cmd.getOr("t", 1ull);
	std::vector<block> key(n),key1(n);
	std::cout << "Size of int: " << sizeof(block) << " bytes" << std::endl;
	PRNG prng(ZeroBlock);
	prng.get<block>(key);
	prng.get<block>(key1);
	Timer timer;
	auto start = timer.setTimePoint("start");
	auto end = start;
	for (u64 i = 0; i < t; ++i){
		for (u64 j = 0; i < n; ++i){
			key[j] = key[j] ^ key1[j];
		}
		end = timer.setTimePoint("d" + std::to_string(i));
	}
	
	//std::cout << timer << std::endl;
	auto tt = std::chrono::duration_cast<std::chrono::microseconds>(end - start).count() / double(1000);
	std::cout << "total " << tt << "ms"<< std::endl;
}

template<typename T>
void perfPaxosImpl(oc::CLP& cmd)
{
	auto n = cmd.getOr("n", 1ull << cmd.getOr("nn", 10));
	u64 maxN = std::numeric_limits<T>::max() - 1;
	auto t = cmd.getOr("t", 1ull);
	//auto rand = cmd.isSet("rand");
	auto v = cmd.getOr("v", cmd.isSet("v") ? 1 : 0);
	auto w = cmd.getOr("w", 3);
	auto ssp = cmd.getOr("ssp", 40);
	auto dt = cmd.isSet("binary") ? PaxosParam::Binary : PaxosParam::GF128;
	auto cols = cmd.getOr("cols", 0);

	PaxosParam pp(n, w, ssp, dt);
	//std::cout << "e=" << pp.size() / double(n) << std::endl;
	if (maxN < pp.size())
	{
		std::cout << "n must be smaller than the index type max value. " LOCATION << std::endl;
		throw RTE_LOC;
	}

	auto m = cols ? cols : 1;
	std::vector<block> key(n);
	oc::Matrix<block> val(n, m), pax(pp.size(), m);
	PRNG prng(ZeroBlock);
	prng.get<block>(key);
	prng.get<block>(val);

	Timer timer;
	auto start = timer.setTimePoint("start");
	auto end = start;
	for (u64 i = 0; i < t; ++i)
	{
		Paxos<T> paxos;
		paxos.init(n, pp, block(i, i));

		if (v > 1)
			paxos.setTimer(timer);

		if (cols)
		{
			paxos.setInput(key);
			paxos.template encode<block>(val, pax);
			timer.setTimePoint("s" + std::to_string(i));
			paxos.template decode<block>(key, val, pax);
		}
		else
		{

			paxos.template solve<block>(key, oc::span<block>(val), oc::span<block>(pax));
			timer.setTimePoint("s" + std::to_string(i));
			paxos.template decode<block>(key, oc::span<block>(val), oc::span<block>(pax));
		}


		end = timer.setTimePoint("d" + std::to_string(i));
	}

	if (v)
		std::cout << timer << std::endl;

	auto tt = std::chrono::duration_cast<std::chrono::microseconds>(end - start).count() / double(1000);
	std::cout << "total " << tt << "ms" << std::endl;
	double D_size_MB = (pp.size() * m * sizeof(block)) / (1024.0 * 1024.0);
	std::cout << "D vector size: " << D_size_MB << " MB" << std::endl;
}

void perfPaxos(oc::CLP& cmd)
{
	auto bits = cmd.getOr("b", 16);
	switch (bits)
	{
	case 8:
		perfPaxosImpl<u8>(cmd);
		break;
	case 16:
		perfPaxosImpl<u16>(cmd);
		break;
	case 32:
		perfPaxosImpl<u32>(cmd);
		break;
	case 64:
		perfPaxosImpl<u64>(cmd);
		break;
	default:
		std::cout << "b must be 8,16,32 or 64. " LOCATION << std::endl;
		throw RTE_LOC;
	}

}

void perfOPRF(oc::CLP& cmd)
{
    // 基本参数设置（从perfPSI中提取）
    auto n = 1ull << cmd.getOr("nn", 10);
    auto t = cmd.getOr("t", 1ull);
    auto v = cmd.isSet("v") ? cmd.getOr("v", 1) : 0;
    auto nt = cmd.getOr("nt", 1);
    bool fakeBase = cmd.isSet("fakeBase");
    
    // VOLE类型设置
    auto type = oc::DefaultMultType;
#ifdef ENABLE_INSECURE_SILVER
    type = cmd.isSet("useSilver") ? oc::MultType::slv5 : type;
#endif
#ifdef ENABLE_BITPOLYMUL
    type = cmd.isSet("useQC") ? oc::MultType::QuasiCyclic : type;
#endif

    PRNG prng(ZeroBlock);
    Timer timer, senderTimer, receiverTimer;
    
    std::cout << "OPRF Performance Test: nt=" << nt 
              << " fakeBase=" << int(fakeBase) 
              << " n=" << n << std::endl;

    // 创建OPRF实例（而非完整PSI）
    RsOprfReceiver oprfRecv;
    RsOprfSender oprfSend;
    
    
    // Bin大小设置（PaXoS vs Baxos选择）
    if (cmd.hasValue("bs") || cmd.hasValue("lbs")) {
        u64 binSize = cmd.getOr("bs", 1ull << cmd.getOr("lbs", 15));
        oprfRecv.mBinSize = binSize;
        oprfSend.mBinSize = binSize;
    }
    
    // 设置VOLE类型
    oprfRecv.setMultType(type);
    oprfSend.setMultType(type);
    
    // 生成测试数据
    std::vector<block> receiverInputs(n), oprfOutputs(n);
    prng.get<block>(receiverInputs);
    
    // 设置计时器
    oprfRecv.setTimer(receiverTimer);
    oprfSend.setTimer(senderTimer);
    
    // 创建本地通信socket
    auto sockets = cp::LocalAsyncSocket::makePair();
    
    // 记录时间点
    auto totalStart = std::chrono::high_resolution_clock::now();
    std::vector<std::chrono::high_resolution_clock::time_point> oprfStarts(t), oprfEnds(t);
    
    // 运行OPRF测试
    for (u64 i = 0; i < t; ++i) {
        timer.setTimePoint("trial_" + std::to_string(i) + "_begin");
        
        // 记录OPRF开始时间
        oprfStarts[i] = std::chrono::high_resolution_clock::now();
        
        // 并发运行OPRF协议
        auto recvTask = oprfRecv.receive(receiverInputs, oprfOutputs, 
                                       prng, sockets[0], nt);
        auto sendTask = oprfSend.send(n, prng, sockets[1], nt);
        
        senderTimer.setTimePoint("begin");
        receiverTimer.setTimePoint("begin");
        
        // 等待OPRF协议完成
        auto results = macoro::sync_wait(
            macoro::when_all_ready(std::move(recvTask), std::move(sendTask))
        );
        
        // 记录OPRF结束时间
        oprfEnds[i] = std::chrono::high_resolution_clock::now();
        
        try { 
            std::get<0>(results).result(); 
        } catch(std::exception& e) {
            std::cout << "Receiver error: " << e.what() << std::endl; 
        }
        
        try { 
            std::get<1>(results).result(); 
        } catch(std::exception& e) {
            std::cout << "Sender error: " << e.what() << std::endl; 
        }
        
        timer.setTimePoint("trial_" + std::to_string(i) + "_end");
    }
    
    auto totalEnd = std::chrono::high_resolution_clock::now();
    
    // 输出性能统计
    if (v) {
        std::cout << "\n=== OPRF Performance Results ===" << std::endl;
        
        // 计算总时间
        auto totalTime = std::chrono::duration_cast<std::chrono::microseconds>(
            totalEnd - totalStart
        ).count() / 1000.0;
        
        // 计算纯OPRF时间
        double totalOprfTime = 0;
        for (u64 i = 0; i < t; ++i) {
            auto oprfTime = std::chrono::duration_cast<std::chrono::microseconds>(
                oprfEnds[i] - oprfStarts[i]
            ).count() / 1000.0;
            totalOprfTime += oprfTime;
        }
        
        std::cout << "Overall timing:" << std::endl;
        std::cout << "Total time: " << totalTime << " ms" << std::endl;
        std::cout << "Pure OPRF time: " << totalOprfTime << " ms" << std::endl;
        std::cout << "Average OPRF time per trial: " << totalOprfTime / t << " ms" << std::endl;
        std::cout << "OPRF time per element: " << totalOprfTime / (t * n) << " ms/element" << std::endl;
        
        std::cout << "\nCommunication:" << std::endl;
        std::cout << "Sender sent: " << sockets[1].bytesSent() << " bytes" << std::endl;
        std::cout << "Receiver sent: " << sockets[0].bytesSent() << " bytes" << std::endl;
        std::cout << "Total communication: " 
                  << (sockets[0].bytesSent() + sockets[1].bytesSent()) 
                  << " bytes" << std::endl;
        
        double bitsPerElement = (sockets[0].bytesSent() + sockets[1].bytesSent()) * 8.0 / n;
        std::cout << "Bits per element: " << bitsPerElement << std::endl;
        
        if (v > 1) {
            std::cout << "\nDetailed timing:" << std::endl;
            std::cout << "Sender:\n" << senderTimer << std::endl;
            std::cout << "Receiver:\n" << receiverTimer << std::endl;
            std::cout << "\nOPRF timing breakdown:" << std::endl;
            for (u64 i = 0; i < t; ++i) {
                auto oprfTime = std::chrono::duration_cast<std::chrono::microseconds>(
                    oprfEnds[i] - oprfStarts[i]
                ).count() / 1000.0;
                std::cout << "Trial " << i << ": " << oprfTime << " ms" << std::endl;
            }
        }
    }
}

void perfOPRFTcp(oc::CLP& cmd)
{
    std::cout << "oprf_tcp is disabled for this coproto build; use --oprf or --shade_full." << std::endl;
}
#endif
#include "RagBenchmark.h"

int main(int argc, char** argv){
    CLP cmd;
    cmd.parse(argc, argv);
    if (cmd.isSet("shade_rag")) {
        const auto workers = cmd.getOr<int>("nt", 4);
        if (workers < 1) {
            std::cerr << "SHADE worker count must be positive.\n";
            return 2;
        }
        runShadeRag(cmd, static_cast<u64>(workers));
#ifndef SHADE_RAG_ONLY
    } else if (cmd.isSet("paxos")) {
        perfPaxos(cmd);  
    } else if (cmd.isSet("gen")) {
        testGen(cmd);
    } else if (cmd.isSet("oprf")) {
        perfOPRF(cmd);
    } else if (cmd.isSet("oprf_tcp")) {
        perfOPRFTcp(cmd);
    } else if (cmd.isSet("shade_full")) {
        perfShadeFull(cmd);
    } else {
        testAdd(cmd);
#else
    } else {
        std::cerr << "Use -shade_rag with -repository, -contributor, -payloads and -output. "
                     "Set -nt to select the worker count (default: 4).\n";
        return 2;
#endif
    }
    return 0;
}
