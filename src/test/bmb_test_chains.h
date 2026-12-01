// Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
// header with the tree's usual license notice.
#ifndef BITCOIN_TEST_BMB_TEST_CHAINS_H
#define BITCOIN_TEST_BMB_TEST_CHAINS_H

//! Shared helpers for U0 chain-isolation tests.
//! Signatures and ChainType values follow spec §13.3 (not invented).

#include <chainparams.h>
#include <chainparamsbase.h>
#include <consensus/params.h>
#include <uint256.h>
#include <util/chaintype.h>

#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

// B1/B2/B3 exact Bitcoin-interval amounts: interval 210000. regtest is not here (B4/B5).
inline const std::vector<std::string>& BmbHalving210000ChainNames()
{
    static const std::vector<std::string> names{"main", "test", "testnet4", "signet", "bmbnet"};
    return names;
}

// Flag-false default chains (plus use sites that also append bmbnet as needed).
inline const std::vector<std::string>& BmbDefaultChainNames()
{
    static const std::vector<std::string> names{"main", "test", "testnet4", "signet", "regtest"};
    return names;
}

inline ChainType BmbChainTypeFromName(const std::string& name)
{
    // LIST_CHAIN_NAMES: "main, test, testnet4, signet, regtest, bmbnet, gncnet"
    // "test" → ChainType::TESTNET (testnet3). §13.3.
    if (name == "main") return ChainType::MAIN;
    if (name == "test") return ChainType::TESTNET;
    if (name == "testnet4") return ChainType::TESTNET4;
    if (name == "signet") return ChainType::SIGNET;
    if (name == "regtest") return ChainType::REGTEST;
    if (name == "bmbnet") return ChainType::BMBNET;
    if (name == "gncnet") return ChainType::GNCNET;
    throw std::runtime_error("unknown spec chain name: " + name);
}

// §13.3: CreateChainParams(const ArgsManager&, ChainType) → unique_ptr<const CChainParams>
template <typename Args>
inline std::unique_ptr<const CChainParams> BmbCreateChainParams(const Args& args, const std::string& chain)
{
    return CreateChainParams(args, BmbChainTypeFromName(chain));
}

template <typename Args>
inline std::unique_ptr<CBaseChainParams> BmbCreateBaseChainParams(const Args& args, const std::string& chain)
{
    // §13.3: CreateBaseChainParams(const ArgsManager&, ChainType)
    return CreateBaseChainParams(args, BmbChainTypeFromName(chain));
}

// nMinimumChainWork / defaultAssumeValid are on Consensus::Params.
// Access via CChainParams::GetConsensus() only. Do not read them as
// CChainParams data members.
inline const uint256& BmbMinimumChainWork(const CChainParams& p)
{
    return p.GetConsensus().nMinimumChainWork;
}

inline const uint256& BmbDefaultAssumeValid(const CChainParams& p)
{
    return p.GetConsensus().defaultAssumeValid;
}

#endif // BITCOIN_TEST_BMB_TEST_CHAINS_H
