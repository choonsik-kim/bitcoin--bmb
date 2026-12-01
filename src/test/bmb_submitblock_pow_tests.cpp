// Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
// header with the tree's usual license notice.
//
// Apply as: src/test/bmb_submitblock_pow_tests.cpp
// §5.5 / §15.3 unit coverage for submitblock PoW range (A):
//   E1a/E2b: CheckProofOfWork is false when the hash exceeds claimed nBits,
//            on default and skip-on (gncnet/bmbnet) params alike.
//   E1b/E2a: CBlockIndex fixture where required nBits ≠ claimed 0x1d00ffff
//            and the header hash meets the claimed (easy) target.
//   Height 1: GetNextWorkRequired is 0x1d00ffff on gncnet and bmbnet.
//
// AcceptBlockHeader / ContextualCheckBlockHeader / ProcessNewBlock /
// NewPoWValidBlock / ActivateBestChain are not in the §13.3 public
// signature list, so this file does not call them. E2a accept-path,
// E4 (NewPoWValidBlock suppression) and E5 (no thread_local ABC hash-skip)
// are documented gaps; functional tests cover E1a/E1b/E2b/E3 via submitblock
// and P2P. Do not invent those assertions.

#include <boost/test/unit_test.hpp>

#include <chain.h>
#include <consensus/params.h>
#include <pow.h>
#include <primitives/block.h>
#include <test/bmb_test_chains.h>
#include <test/util/setup_common.h>

#include <memory>
#include <string>

BOOST_FIXTURE_TEST_SUITE(bmb_submitblock_pow_tests, BasicTestingSetup)

static std::unique_ptr<const CChainParams> NamedParams(const BasicTestingSetup& self, const std::string& chain)
{
    return BmbCreateChainParams(*self.m_node.args, chain);
}

static const unsigned int DIFF1_NBITS = 0x1d00ffff;

static void MineHeader(CBlockHeader& hdr, const Consensus::Params& params)
{
    hdr.nNonce = 0;
    while (!CheckProofOfWork(hdr.GetHash(), hdr.nBits, params)) {
        BOOST_REQUIRE_MESSAGE(++hdr.nNonce != 0,
                              "nonce space exhausted mining nBits 0x1d00ffff");
    }
}

static void MakeHighHash(CBlockHeader& hdr, const Consensus::Params& params)
{
    hdr.nNonce = 0;
    if (!CheckProofOfWork(hdr.GetHash(), hdr.nBits, params)) {
        return;
    }
    do {
        BOOST_REQUIRE_MESSAGE(++hdr.nNonce != 0, "could not find a high-hash nonce");
    } while (CheckProofOfWork(hdr.GetHash(), hdr.nBits, params));
}

// ---------------------------------------------------------------------------
// §15.3 one-line check: height 1 required nBits is 0x1d00ffff
// (non-boundary, fPowAllowMinDifficultyBlocks=false, genesis bits echoed).
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(e_height1_required_nbits_is_diff1)
{
    for (const char* chain : {"gncnet", "bmbnet"}) {
        const auto holder = NamedParams(*this, chain);
        const auto& p = holder->GetConsensus();

        CBlockIndex last;
        last.nHeight = 0;
        last.nBits = DIFF1_NBITS;
        last.nTime = 1500000000;
        last.pprev = nullptr;

        CBlockHeader hdr;
        hdr.nTime = last.nTime + 600;
        hdr.nBits = DIFF1_NBITS;

        const unsigned int next = GetNextWorkRequired(&last, &hdr, p);
        BOOST_CHECK_MESSAGE(next == DIFF1_NBITS,
                            std::string(chain) +
                                " height-1 GetNextWorkRequired must be 0x1d00ffff, got " +
                                std::to_string(next));
    }
}

// ---------------------------------------------------------------------------
// E1a / E2b header matrix: hash above the claimed 0x1d00ffff target.
// CheckProofOfWork must fail on default chains and on skip-on chains
// (the skip flag must not affect the hash check).
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(e1a_e2b_high_hash_fails_checkproofofwork)
{
    CBlockHeader hdr;
    hdr.nVersion = 1;
    hdr.nTime = 1500000000;
    hdr.nBits = DIFF1_NBITS;

    for (const char* chain : {"main", "test", "testnet4", "signet", "regtest", "gncnet", "bmbnet"}) {
        const auto holder = NamedParams(*this, chain);
        const auto& p = holder->GetConsensus();
        MakeHighHash(hdr, p);
        BOOST_CHECK_MESSAGE(!CheckProofOfWork(hdr.GetHash(), hdr.nBits, p),
                            std::string(chain) +
                                " E1a/E2b: hash above claimed 0x1d00ffff must fail CheckProofOfWork");
    }
}

// ---------------------------------------------------------------------------
// E1b / E2a fixture: non-boundary height 100, prev nBits 0x1c00ffff (harder).
// Required should echo prev (or otherwise differ from claimed difficulty 1).
// Claimed 0x1d00ffff, hash meets that easy target.
// Accept/reject of bad-diffbits is not asserted (no §13.3 hook).
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(e1b_e2a_claimed_diff1_differs_from_required)
{
    CBlockIndex last;
    last.nHeight = 100;
    last.nBits = 0x1c00ffff;
    last.nTime = 1500000000;
    last.pprev = nullptr;

    CBlockHeader hdr;
    hdr.nVersion = 1;
    hdr.nTime = last.nTime + 600;
    hdr.nBits = DIFF1_NBITS;

    bool mined = false;
    for (const char* chain : {"main", "regtest", "gncnet", "bmbnet"}) {
        const auto holder = NamedParams(*this, chain);
        const auto& p = holder->GetConsensus();
        const unsigned int required = GetNextWorkRequired(&last, &hdr, p);
        BOOST_CHECK_MESSAGE(required != DIFF1_NBITS,
                            std::string(chain) +
                                " E1b/E2a fixture: required nBits must differ from claimed 0x1d00ffff, got " +
                                std::to_string(required));
        if (!mined) {
            MineHeader(hdr, p);
            mined = true;
        }
        BOOST_CHECK_MESSAGE(CheckProofOfWork(hdr.GetHash(), hdr.nBits, p),
                            std::string(chain) +
                                " E1b/E2a: hash must meet claimed 0x1d00ffff");
    }

    const auto& def = NamedParams(*this, "main")->GetConsensus();
    const auto& gnc = NamedParams(*this, "gncnet")->GetConsensus();
    const auto& bmb = NamedParams(*this, "bmbnet")->GetConsensus();
    BOOST_CHECK(!def.fAllowSubmitBlockSkipPoW); // E1b: skip off, bad-diffbits must still apply
    BOOST_CHECK(gnc.fAllowSubmitBlockSkipPoW);  // E2a: skip on (bad-diffbits only)
    BOOST_CHECK(bmb.fAllowSubmitBlockSkipPoW);
}

BOOST_AUTO_TEST_SUITE_END()
