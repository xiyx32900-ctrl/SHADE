#pragma once

#include <algorithm>
#include <cstdint>
#include <fstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace rag {

using Bytes = std::vector<std::uint8_t>;
constexpr std::size_t tokenSize = 64;
constexpr std::size_t headerSize = tokenSize + 4;

inline std::uint8_t hexDigit(char digit)
{
    if (digit >= '0' && digit <= '9') return digit - '0';
    if (digit >= 'a' && digit <= 'f') return digit - 'a' + 10;
    throw std::runtime_error("Expected lowercase hexadecimal input");
}

inline Bytes decodeHex(const std::string& value)
{
    if (value.size() % 2 != 0) throw std::runtime_error("Invalid hexadecimal length");
    Bytes bytes(value.size() / 2);
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        bytes[i] = (hexDigit(value[i * 2]) << 4) | hexDigit(value[i * 2 + 1]);
    }
    return bytes;
}

inline void validateToken(const std::string& value)
{
    if (value.size() != tokenSize) throw std::runtime_error("Expected a SHA-256 token");
    for (char digit : value) hexDigit(digit);
}

struct Payloads {
    std::unordered_map<std::string, Bytes> records;
    std::size_t width = headerSize;
};

inline Payloads loadPayloads(const std::string& path)
{
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot read payload file " + path);
    Payloads payloads;
    for (std::string line; std::getline(input, line);) {
        if (line.size() < tokenSize + 2 || line[tokenSize] != '\t') {
            throw std::runtime_error("Expected token and hexadecimal payload separated by a tab");
        }
        const std::string token = line.substr(0, tokenSize);
        validateToken(token);
        const auto text = decodeHex(line.substr(tokenSize + 1));
        if (text.empty() || text.size() > UINT32_MAX) {
            throw std::runtime_error("Unsupported record length");
        }
        Bytes frame(token.begin(), token.end());
        auto len = static_cast<std::uint32_t>(text.size());
        for (auto shift : {24, 16, 8, 0}) frame.push_back(static_cast<std::uint8_t>(len >> shift));
        frame.insert(frame.end(), text.begin(), text.end());
        payloads.width = std::max(payloads.width, frame.size());
        if (!payloads.records.emplace(token, std::move(frame)).second) {
            throw std::runtime_error("Repeated token in payload file");
        }
    }
    for (auto& record : payloads.records) record.second.resize(payloads.width);
    return payloads;
}

inline void writeRecord(std::ostream& output, const Bytes& frame)
{
    if (frame.size() < headerSize) throw std::runtime_error("Truncated record frame");
    if (std::all_of(frame.begin(), frame.end(), [](std::uint8_t byte) { return byte == 0; })) return;
    const std::string token(frame.begin(), frame.begin() + tokenSize);
    validateToken(token);
    std::size_t length = 0;
    for (std::size_t i = tokenSize; i < headerSize; ++i) length = (length << 8) | frame[i];
    if (length == 0 || length > frame.size() - headerSize) {
        throw std::runtime_error("Invalid record length");
    }
    constexpr char digits[] = "0123456789abcdef";
    output << token << '\t';
    for (std::size_t i = headerSize; i < headerSize + length; ++i) {
        output << digits[frame[i] >> 4] << digits[frame[i] & 0x0f];
    }
    output << '\n';
}

} // namespace rag
