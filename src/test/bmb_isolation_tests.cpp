// Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
// header with the tree's usual license notice.
//
// Apply as: src/test/bmb_isolation_tests.cpp
// Covers flags, C1–C4 (flag matrix here; ConnectBlock behavior also in
// functional tests), D1–D5, M2 ASERT header exception, F1–F4, M3 empty
// assumevalid/minchainwork, gncnet nPowTargetSpacing=600, gncnet
// fPowNoRetargeting must not be true.

#include <boost/test/unit_test.hpp>

#include <chain.h>
#include <chainparams.h>
#include <chainparamsbase.h>
#include <consensus/params.h>
#include <consensus/amount.h>
#include <pow.h>
#include <validation.h>
#include <test/bmb_test_chains.h>
#include <test/util/setup_common.h>
#include <uint256.h>

#include <string>

BOOST_FIXTURE_TEST_SUITE(bmb_isolation_tests, BasicTestingSetup)

static std::unique_ptr<const CChainParams> NamedParams(const BasicTestingSetup& self, const std::string& chain)
{
    return BmbCreateChainParams(*self.m_node.args, chain);
}

static std::unique_ptr<CBaseChainParams> NamedBaseParams(const BasicTestingSetup& self, const std::string& chain)
{
    return BmbCreateBaseChainParams(*self.m_node.args, chain);
}

// ---------------------------------------------------------------------------
// Flag matrix (§3.1) and C-related flags (C1–C4)
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(flag_matrix_asert_height1_subsidy)
{
    const auto main = NamedParams(*this, "main");
    const auto test = NamedParams(*this, "test");
    const auto test4 = NamedParams(*this, "testnet4");
    const auto signet = NamedParams(*this, "signet");
    const auto regtest = NamedParams(*this, "regtest");
    const auto bmb = NamedParams(*this, "bmbnet");
    const auto gnc = NamedParams(*this, "gncnet");

    const Consensus::Params* defaults[] = {
        &main->GetConsensus(), &test->GetConsensus(), &test4->GetConsensus(),
        &signet->GetConsensus(), &regtest->GetConsensus()
    };
    for (const auto* p : defaults) {
        BOOST_CHECK(!p->fBmbASERT);
        BOOST_CHECK(!p->fBmbHeight1CoinbaseException);
        BOOST_CHECK(!p->fAllowSubmitBlockSkipPoW);
        BOOST_CHECK(!p->fGncSubsidySchedule);
    }

    const auto& bp = bmb->GetConsensus();
    BOOST_CHECK(bp.fBmbASERT);
    BOOST_CHECK(bp.fBmbHeight1CoinbaseException);
    BOOST_CHECK(!bp.fGncSubsidySchedule);
    // §13.5 / §15 (A): 춘식 결정 — true. Meaning is bad-diffbits skip only;
    // hash PoW stays checked (E2b). Flag may be renamed to
    // fAllowSubmitBlockSkipDiffBits; if so, adjust this identifier only.
    BOOST_CHECK(bp.fAllowSubmitBlockSkipPoW);

    const auto& gp = gnc->GetConsensus();
    BOOST_CHECK(!gp.fBmbASERT);
    BOOST_CHECK(!gp.fBmbHeight1CoinbaseException);
    BOOST_CHECK(gp.fAllowSubmitBlockSkipPoW); // §13.5 결정, 의미는 bad-diffbits만
    BOOST_CHECK(gp.fGncSubsidySchedule);
    BOOST_CHECK_EQUAL(gp.nGncForkHeight, 556760);
}

BOOST_AUTO_TEST_CASE(gncnet_spacing_and_no_retargeting)
{
    const auto gnc = NamedParams(*this, "gncnet");
    const auto& p = gnc->GetConsensus();
    // Spec §4.2: do not change nPowTargetSpacing to 5 seconds before DAA is settled.
    BOOST_CHECK_EQUAL(p.nPowTargetSpacing, 600);
    // fPowNoRetargeting=true contradicts the 556760 nBits reset. gncnet only.
    // Do not assert this on regtest (upstream regtest typically sets it true).
    BOOST_CHECK(!p.fPowNoRetargeting);
}

BOOST_AUTO_TEST_CASE(m3_assumevalid_minchainwork_remain_empty)
{
    // Spec §3.2 M3 / §9: do not invent values. Keep empty until after local rebuild.
    for (const char* chain : {"gncnet", "bmbnet"}) {
        const auto holder = NamedParams(*this, chain);
        BOOST_CHECK_MESSAGE(BmbMinimumChainWork(*holder) == uint256{},
                            std::string(chain) + " nMinimumChainWork must stay empty");
        BOOST_CHECK_MESSAGE(BmbDefaultAssumeValid(*holder) == uint256{},
                            std::string(chain) + " defaultAssumeValid must stay empty");
    }
}

// ---------------------------------------------------------------------------
// D1 / D2 — GetNextWorkRequired
// §13.3: unsigned int GetNextWorkRequired(const CBlockIndex* pindexLast, const CBlockHeader *pblock, const Consensus::Params&)
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(d1_default_chain_height_52501_matches_bitcoin_daa)
{
    // 52501 is not a 2016-period boundary (2016*26=52416, next is 54432).
    // Bitcoin DAA therefore echoes the previous nBits.
    const auto main = NamedParams(*this, "main");
    const auto& p = main->GetConsensus();
    BOOST_REQUIRE(!p.fBmbASERT);

    CBlockIndex last;
    last.nHeight = 52500;
    last.nBits = 0x1d00ffff;
    last.nTime = 1500000000;
    last.pprev = nullptr;

    CBlockHeader hdr;
    hdr.nTime = last.nTime + 600;
    hdr.nBits = 0x1d00ffff;

    const unsigned int next = GetNextWorkRequired(&last, &hdr, p);
    BOOST_CHECK_EQUAL(next, 0x1d00ffffu);
}

BOOST_AUTO_TEST_CASE(d2_bmbnet_52501_differs_from_bitcoin_daa)
{
    // §13.2 / §14: do not fix an exact 52501 nBits from source constants.
    // 0x1a01a53d is the ASERT *input* anchor, not the 52501 output.
    // Procedure: pindexLast is height 52500, with pprev = height 52499 so that
    //   nHeightDiff = 0
    //   nTimeDiff   = time(52500) - time(52499)
    // CalculateASERT is internal to pow.cpp (not in pow.h); do not call it.
    // Fixture times are test-local, not an official on-chain anchor timestamp.
    // Assertion: same headers, Bitcoin non-boundary DAA echoes prev nBits;
    // bmbnet ASERT must differ. Prev bits are 0x1d00ffff (not the anchor) so
    // the echo cannot be mistaken for an "on-schedule returns anchor bits" claim.
    const auto main = NamedParams(*this, "main");
    const auto bmb = NamedParams(*this, "bmbnet");
    BOOST_REQUIRE(!main->GetConsensus().fBmbASERT);
    BOOST_REQUIRE(bmb->GetConsensus().fBmbASERT);

    CBlockIndex prev; // height 52499, anchor->pprev
    prev.nHeight = 52499;
    prev.nBits = 0x1d00ffff;
    prev.nTime = 1500000000;
    prev.pprev = nullptr;

    CBlockIndex last; // height 52500, pindexLast for work at 52501
    last.nHeight = 52500;
    last.nBits = 0x1d00ffff;
    last.nTime = 1500000600; // fixture: nTimeDiff = 600
    last.pprev = &prev;

    CBlockHeader hdr;
    hdr.nTime = last.nTime + 600;
    hdr.nBits = 0x1d00ffff;

    const unsigned int bitcoin_bits = GetNextWorkRequired(&last, &hdr, main->GetConsensus());
    const unsigned int asert_bits = GetNextWorkRequired(&last, &hdr, bmb->GetConsensus());
    BOOST_CHECK_EQUAL(bitcoin_bits, 0x1d00ffffu);
    BOOST_CHECK_MESSAGE(asert_bits != bitcoin_bits,
                        "D2: bmbnet GetNextWorkRequired at height 52501 must differ from "
                        "the Bitcoin non-boundary echo of prev nBits; got " +
                            std::to_string(asert_bits) +
                            " (do not treat 0x1a01a53d as the expected output)");
}

// ---------------------------------------------------------------------------
// D3 D4 D5 and M2 — PermittedDifficultyTransition
// §13.3: bool PermittedDifficultyTransition(const Consensus::Params& params, int64_t height, uint32_t old_nbits, uint32_t new_nbits)
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(d3_gncnet_556760_nbits_reset_permitted)
{
    const auto gnc = NamedParams(*this, "gncnet");
    BOOST_CHECK(PermittedDifficultyTransition(gnc->GetConsensus(), 556760, 0x173218a5, 0x1d00ffff));
}

BOOST_AUTO_TEST_CASE(d4_gncnet_556761_same_nbits_permitted)
{
    const auto gnc = NamedParams(*this, "gncnet");
    BOOST_CHECK(PermittedDifficultyTransition(gnc->GetConsensus(), 556761, 0x1d00ffff, 0x1d00ffff));
}

BOOST_AUTO_TEST_CASE(d5_default_chain_rejects_nbits_change_off_period)
{
    // 556760 % 2016 = 344, not a period boundary — same numbers as D3, opposite expectation.
    const auto main = NamedParams(*this, "main");
    BOOST_CHECK(!PermittedDifficultyTransition(main->GetConsensus(), 556760, 0x173218a5, 0x1d00ffff));
    // Another generic off-period height (100 % 2016 != 0).
    BOOST_CHECK(!PermittedDifficultyTransition(main->GetConsensus(), 100, 0x1d00ffff, 0x1c100000));
}

BOOST_AUTO_TEST_CASE(m2_bmbnet_asert_skips_2016_period_rule_from_52501)
{
    const auto bmb = NamedParams(*this, "bmbnet");
    const auto& p = bmb->GetConsensus();
    BOOST_REQUIRE(p.fBmbASERT);
    // Spec §3.2 M2: when fBmbASERT and height >= 52501, do not apply the
    // Bitcoin 2016-period 4x clamp in this function.
    BOOST_CHECK(PermittedDifficultyTransition(p, 52501, 0x1a01a53d, 0x1a020000));
    // Strict reading of "높이 ≥ 52501": height 52500 is still the Bitcoin rule.
    // 52500 is not a 2016 boundary (52416 + 84), so a change is rejected.
    BOOST_CHECK(!PermittedDifficultyTransition(p, 52500, 0x1a01a53d, 0x1a020000));
}

BOOST_AUTO_TEST_CASE(d_no_success_expectation_for_gncnet_nbits_change_after_556760)
{
    // Spec §5.4: 556761 이후 nBits가 바뀌는 경우는 DAA 미확정 —
    // 이번 테스트에 성공 기대를 넣지 않는다. No BOOST_CHECK of allow or reject.
    BOOST_TEST_MESSAGE("DAA after gncnet 556760 is undetermined; not asserting "
                       "PermittedDifficultyTransition(gncnet, 556761, 0x1d00ffff, <other>)");
}

// ---------------------------------------------------------------------------
// F1–F4 ports
// §13.3: uint16_t CBaseChainParams::RPCPort() const
//        uint16_t CChainParams::GetDefaultPort() const
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(f_ports)
{
    // F1 / F2
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "bmbnet")->RPCPort(), 8337);
    BOOST_CHECK_EQUAL(NamedParams(*this, "bmbnet")->GetDefaultPort(), 8338);

    // F3
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "gncnet")->RPCPort(), 18537);
    BOOST_CHECK_EQUAL(NamedParams(*this, "gncnet")->GetDefaultPort(), 18538);

    // F4
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "main")->RPCPort(), 8332);
    BOOST_CHECK_EQUAL(NamedParams(*this, "main")->GetDefaultPort(), 8333);
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "test")->RPCPort(), 18332);
    BOOST_CHECK_EQUAL(NamedParams(*this, "test")->GetDefaultPort(), 18333);
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "testnet4")->RPCPort(), 48332);
    BOOST_CHECK_EQUAL(NamedParams(*this, "testnet4")->GetDefaultPort(), 48333);
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "signet")->RPCPort(), 38332);
    BOOST_CHECK_EQUAL(NamedParams(*this, "signet")->GetDefaultPort(), 38333);
    BOOST_CHECK_EQUAL(NamedBaseParams(*this, "regtest")->RPCPort(), 18443);
    BOOST_CHECK_EQUAL(NamedParams(*this, "regtest")->GetDefaultPort(), 18444);
}

// ---------------------------------------------------------------------------
// C1–C4: flag side (behavior is also in functional tests).
// Height-1 exemption amount 19,687,503.125 BTC = 1,968,750,312,500,000 sat
// is the observed passing value, not a newly fixed consensus cap (§3.2 H3).
// ---------------------------------------------------------------------------

BOOST_AUTO_TEST_CASE(c_height1_exception_flag_matrix)
{
    // C1: exemption on bmbnet. C2: off on main, testnet3, testnet4, signet, regtest.
    // C3: off on gncnet. C4: exemption is height==1 only.
    BOOST_CHECK(NamedParams(*this, "bmbnet")->GetConsensus().fBmbHeight1CoinbaseException);
    for (const char* chain : {"main", "test", "testnet4", "signet", "regtest", "gncnet"}) {
        BOOST_CHECK_MESSAGE(!NamedParams(*this, chain)->GetConsensus().fBmbHeight1CoinbaseException,
                            std::string(chain) + " must not grant the height-1 coinbase exception");
    }
}

BOOST_AUTO_TEST_CASE(c2_testnet4_height1_subsidy_is_50)
{
    // §14 C2: testnet4 is included. Height-1 subsidy is 50 BTC. Flag is false.
    // Oversize coinbase → bad-cb-amount is covered functionally on regtest
    // (same height-1 subsidy 50); this unit case locks testnet4's amount/flag.
    const auto holder = NamedParams(*this, "testnet4");
    const auto& p = holder->GetConsensus();
    BOOST_CHECK(!p.fBmbHeight1CoinbaseException);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(1, p), 50 * COIN);
}

BOOST_AUTO_TEST_SUITE_END()
