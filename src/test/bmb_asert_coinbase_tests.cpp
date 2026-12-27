// Copyright (c) 2026 BMB tests.
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.
//
// bmbnet standard Bitcoin ABC aserti3-2d vectors, on-chain bmbnet samples,
// and the bmbnet height-1 coinbase cap (19,687,503.125 BMB + fees).

#include <boost/test/unit_test.hpp>

#include <arith_uint256.h>
#include <chain.h>
#include <chainparams.h>
#include <consensus/amount.h>
#include <consensus/params.h>
#include <pow.h>
#include <primitives/block.h>
#include <test/bmb_test_chains.h>
#include <test/util/setup_common.h>
#include <uint256.h>
#include <validation.h>

#include <cstdint>
#include <memory>
#include <string>
#include <vector>

// CalculateASERT is defined in pow.cpp with external linkage but not declared in pow.h.
arith_uint256 CalculateASERT(const arith_uint256& refTarget,
                             const int64_t nPowTargetSpacing,
                             const int64_t nTimeDiff,
                             const int64_t nHeightDiff,
                             const arith_uint256& powLimit,
                             const int64_t nHalfLife);

BOOST_FIXTURE_TEST_SUITE(bmb_asert_coinbase_tests, BasicTestingSetup)

static constexpr int64_t HALF_LIFE = 172800; // 2 days
static constexpr int64_t SPACING = 600;
static constexpr uint32_t BMB_ANCHOR_BITS = 0x1a01a53d; // bmbnet block 52500

BOOST_AUTO_TEST_CASE(calculate_asert_abc_standard_vectors)
{
    const auto bmb = BmbCreateChainParams(*m_node.args, "bmbnet");
    const auto& params = bmb->GetConsensus();
    const arith_uint256 powLimit = UintToArith256(params.powLimit);
    const uint32_t powLimit_nBits = powLimit.GetCompact();
    arith_uint256 initialTarget = powLimit >> 4;
    int64_t height = 0;
    static const int64_t parent_time_diff = 600;

    // Steady schedule keeps the target.
    arith_uint256 nextTarget = CalculateASERT(initialTarget, SPACING, parent_time_diff + 600, ++height, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget == initialTarget);

    // Half the expected time: target shrinks.
    nextTarget = CalculateASERT(initialTarget, SPACING, parent_time_diff + 600 + 300, ++height, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget < initialTarget);

    // Making up the shortfall restores the initial target.
    arith_uint256 prevTarget = nextTarget;
    nextTarget = CalculateASERT(initialTarget, SPACING, parent_time_diff + 600 + 300 + 900, ++height, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget > prevTarget);
    BOOST_CHECK(nextTarget == initialTarget);

    // Two days ahead of schedule doubles the target.
    prevTarget = nextTarget;
    nextTarget = CalculateASERT(prevTarget, SPACING, parent_time_diff + 288 * 1200, 288, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget == prevTarget * 2);

    // Two days behind schedule halves the target.
    prevTarget = nextTarget;
    nextTarget = CalculateASERT(prevTarget, SPACING, parent_time_diff + 288 * 0, 288, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget == prevTarget / 2);
    BOOST_CHECK(nextTarget == initialTarget);

    // Ramp up to powLimit.
    for (size_t k = 0; k < 3; k++) {
        prevTarget = nextTarget;
        nextTarget = CalculateASERT(prevTarget, SPACING, parent_time_diff + 288 * 1200, 288, powLimit, HALF_LIFE);
        BOOST_CHECK(nextTarget == prevTarget * 2);
        BOOST_CHECK(nextTarget < powLimit);
        BOOST_CHECK(nextTarget.GetCompact() != powLimit_nBits);
    }
    prevTarget = nextTarget;
    nextTarget = CalculateASERT(prevTarget, SPACING, parent_time_diff + 288 * 1200, 288, powLimit, HALF_LIFE);
    BOOST_CHECK(nextTarget == prevTarget * 2);
    BOOST_CHECK_EQUAL(nextTarget.GetCompact(), powLimit_nBits);

    // Overflow clamps to powLimit.
    nextTarget = CalculateASERT(prevTarget, SPACING, parent_time_diff + 512 * 144 * 600, 0, powLimit, HALF_LIFE);
    BOOST_CHECK_EQUAL(nextTarget.GetCompact(), powLimit_nBits);

    // Underflow clamps to 1.
    nextTarget = CalculateASERT(powLimit, SPACING, 0, 2 * (256 - 33) * 144, powLimit, HALF_LIFE);
    BOOST_CHECK_EQUAL(nextTarget.GetCompact(), arith_uint256(1).GetCompact());

    struct calc_params {
        arith_uint256 refTarget;
        int64_t targetSpacing;
        int64_t timeDiff;
        int64_t heightDiff;
        arith_uint256 expectedTarget;
        uint32_t expectednBits;
    };
    const arith_uint256 SINGLE_300_TARGET = UintToArith256(uint256{"00000000ffb1ffffffffffffffffffffffffffffffffffffffffffffffffffff"});
    const arith_uint256 FUNNY_REF_TARGET = UintToArith256(uint256{"000000008000000000000000000fffffffffffffffffffffffffffffffffffff"});

    // timeDiff excludes parent_time_diff, which is added in the loop (Bitcoin ABC pow_tests).
    const std::vector<calc_params> calculate_args = {
        {powLimit, 600, 0, 2 * 144, powLimit >> 1, 0x1c7fffff},
        {powLimit, 600, 0, 4 * 144, powLimit >> 2, 0x1c3fffff},
        {powLimit >> 1, 600, 0, 2 * 144, powLimit >> 2, 0x1c3fffff},
        {powLimit >> 2, 600, 0, 2 * 144, powLimit >> 3, 0x1c1fffff},
        {powLimit >> 3, 600, 0, 2 * 144, powLimit >> 4, 0x1c0fffff},
        {powLimit, 600, 0, 2 * (256 - 34) * 144, 3, 0x01030000},
        {powLimit, 600, 0, 2 * (256 - 34) * 144 + 119, 3, 0x01030000},
        {powLimit, 600, 0, 2 * (256 - 34) * 144 + 120, 2, 0x01020000},
        {powLimit, 600, 0, 2 * (256 - 33) * 144 - 1, 2, 0x01020000},
        {powLimit, 600, 0, 2 * (256 - 33) * 144, 1, 0x01010000},
        {powLimit, 600, 0, 2 * (256 - 32) * 144, 1, 0x01010000},
        {1, 600, 0, 2 * (256 - 32) * 144, 1, 0x01010000},
        {powLimit, 600, 2 * (512 - 32) * 144, 0, powLimit, powLimit_nBits},
        {1, 600, (512 - 64) * 144 * 600, 0, powLimit, powLimit_nBits},
        {powLimit, 600, 300, 1, SINGLE_300_TARGET, 0x1d00ffb1},
        {FUNNY_REF_TARGET, 600, 600 * 2 * 33 * 144, 0, powLimit, powLimit_nBits},
        {1, 600, 600 * 2 * 256 * 144, 0, powLimit, powLimit_nBits},
        {1, 600, 600 * 2 * 224 * 144 - 1, 0, arith_uint256(0xffff8) << 204, powLimit_nBits},
    };

    for (const auto& v : calculate_args) {
        nextTarget = CalculateASERT(v.refTarget, v.targetSpacing, parent_time_diff + v.timeDiff, v.heightDiff, powLimit, HALF_LIFE);
        BOOST_CHECK_MESSAGE(nextTarget == v.expectedTarget && nextTarget.GetCompact() == v.expectednBits,
                            "timeDiff=" + std::to_string(parent_time_diff + v.timeDiff) +
                                " heightDiff=" + std::to_string(v.heightDiff) +
                                " got=" + nextTarget.ToString());
    }
}

BOOST_AUTO_TEST_CASE(calculate_asert_negative_exponent_floor)
{
    // Negative exponent: shifts = exponent >> 16 must floor (arithmetic shift), not truncate toward zero.
    const auto bmb = BmbCreateChainParams(*m_node.args, "bmbnet");
    const arith_uint256 powLimit = UintToArith256(bmb->GetConsensus().powLimit);
    arith_uint256 ref;
    ref.SetCompact(BMB_ANCHOR_BITS);

    // On schedule (nTimeDiff == spacing * (nHeightDiff + 1)): unchanged target.
    BOOST_CHECK(CalculateASERT(ref, SPACING, 1200, 1, powLimit, HALF_LIFE) == ref);
    // Sub-unit deviations truncate to exponent 0 (C++ division toward zero), as in Bitcoin ABC.
    BOOST_CHECK(CalculateASERT(ref, SPACING, 1199, 1, powLimit, HALF_LIFE) == ref);
    BOOST_CHECK(CalculateASERT(ref, SPACING, 1201, 1, powLimit, HALF_LIFE) == ref);

    // One half-life behind schedule: target halves.
    BOOST_CHECK(CalculateASERT(ref, SPACING, 1200 - HALF_LIFE, 1, powLimit, HALF_LIFE) == ref >> 1);
    // One half-life ahead: target doubles.
    BOOST_CHECK(CalculateASERT(ref, SPACING, 1200 + HALF_LIFE, 1, powLimit, HALF_LIFE) == ref << 1);

    // nTimeDiff = -170400, nHeightDiff = 1 -> numerator -171600 -> exponent = -171600*65536/172800 = -65080 (negative, > -65536).
    // Floor split: shifts = -1, frac = 456. With shifts truncated toward zero the result would be near ref instead.
    const int64_t exponent = ((-170400 - SPACING * 2) * 65536) / HALF_LIFE;
    BOOST_CHECK_EQUAL(exponent, -65080);
    const int64_t shifts = exponent >> 16;
    BOOST_CHECK_EQUAL(shifts, -1);
    const uint64_t frac = uint16_t(exponent);
    BOOST_CHECK_EQUAL(frac, 456u);
    const uint64_t factor = 65536 + ((195766423245049ull * frac + 971821376ull * frac * frac + 5127ull * frac * frac * frac + (1ull << 47)) >> 48);
    arith_uint256 expected = ref * factor;
    expected >>= 16 + 1;
    const arith_uint256 got = CalculateASERT(ref, SPACING, -170400, 1, powLimit, HALF_LIFE);
    BOOST_CHECK(got == expected);
    BOOST_CHECK(got < ref);
    BOOST_CHECK(got > (ref >> 2));
}

// On-chain bmbnet samples: (height, time(height-1), time(52499), expected nBits).
// nTimeDiff = time(height-1) - time(52499); nHeightDiff = (height-1) - 52500.
struct BmbSample {
    int height;
    int64_t time_prev;
    int64_t time_anchor_parent;
    uint32_t bits;
};

static const BmbSample BMB_SAMPLES[] = {
    {52501, 1786264323, 1786263982, 0x1a01a4cd},
    {52502, 1786264679, 1786263982, 0x1a01a465},
};

BOOST_AUTO_TEST_CASE(bmbnet_asert_onchain_samples)
{
    const auto bmb = BmbCreateChainParams(*m_node.args, "bmbnet");
    const auto& p = bmb->GetConsensus();
    BOOST_REQUIRE(p.fBmbASERT);
    const arith_uint256 powLimit = UintToArith256(p.powLimit);
    arith_uint256 ref;
    ref.SetCompact(BMB_ANCHOR_BITS);

    for (const auto& s : BMB_SAMPLES) {
        const int64_t nHeightDiff = (s.height - 1) - 52500;
        const int64_t nTimeDiff = s.time_prev - s.time_anchor_parent;
        const arith_uint256 t = CalculateASERT(ref, SPACING, nTimeDiff, nHeightDiff, powLimit, HALF_LIFE);
        BOOST_CHECK_MESSAGE(t.GetCompact() == s.bits,
                            "height " + std::to_string(s.height) + " expected " + std::to_string(s.bits) +
                                " got " + std::to_string(t.GetCompact()));

        // Same through GetNextWorkRequired with a synthetic index chain.
        std::vector<CBlockIndex> idx(s.height); // index h holds height h
        for (int h = 52499; h <= s.height - 1; ++h) {
            idx[h].nHeight = h;
            idx[h].nBits = BMB_ANCHOR_BITS;
            idx[h].pprev = h > 52499 ? &idx[h - 1] : nullptr;
            idx[h].nTime = 0;
        }
        idx[52499].nTime = s.time_anchor_parent;
        idx[s.height - 1].nTime = s.time_prev;
        CBlockHeader hdr;
        hdr.nTime = s.time_prev + 600;
        const unsigned int next = GetNextWorkRequired(&idx[s.height - 1], &hdr, p);
        BOOST_CHECK_MESSAGE(next == s.bits,
                            "GetNextWorkRequired height " + std::to_string(s.height) + " got " + std::to_string(next));
    }
}

static constexpr CAmount HEIGHT1_CAP = 1968750312500000LL; // 19,687,503.125 BMB

BOOST_AUTO_TEST_CASE(bmbnet_height1_coinbase_cap)
{
    const auto bmb = BmbCreateChainParams(*m_node.args, "bmbnet");
    const auto& p = bmb->GetConsensus();
    BOOST_REQUIRE(p.fBmbHeight1CoinbaseException);

    // Height 1: exactly 19,687,503.125 BMB allowed; +1 sat over the cap is over the limit.
    BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(1, 0, p), HEIGHT1_CAP);
    BOOST_CHECK(!(HEIGHT1_CAP > GetBmbCoinbaseRewardLimit(1, 0, p)));
    BOOST_CHECK(HEIGHT1_CAP + 1 > GetBmbCoinbaseRewardLimit(1, 0, p));
    // Fees raise the height-1 limit one-for-one.
    BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(1, 12345, p), HEIGHT1_CAP + 12345);
    BOOST_CHECK(HEIGHT1_CAP + 12345 + 1 > GetBmbCoinbaseRewardLimit(1, 12345, p));

    // Height >= 2: cap does not apply; limit is the unchanged GetBlockSubsidy + fees.
    for (int h : {0, 2, 3, 52501, 72377}) {
        BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(h, 0, p), GetBlockSubsidy(h, p));
        BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(h, 777, p), GetBlockSubsidy(h, p) + 777);
        BOOST_CHECK(GetBmbCoinbaseRewardLimit(h, 0, p) < HEIGHT1_CAP);
    }
}

BOOST_AUTO_TEST_CASE(other_chains_height1_limit_unchanged)
{
    for (const char* chain : {"main", "test", "testnet4", "signet", "regtest", "gncnet"}) {
        const auto holder = BmbCreateChainParams(*m_node.args, chain);
        const auto& p = holder->GetConsensus();
        BOOST_CHECK_MESSAGE(!p.fBmbHeight1CoinbaseException, chain);
        for (int h : {0, 1, 2, 100}) {
            BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(h, 0, p), GetBlockSubsidy(h, p));
        }
    }
}


BOOST_AUTO_TEST_CASE(bmbnet_subsidy_3125_and_halving)
{
    const auto bmb = BmbCreateChainParams(*m_node.args, "bmbnet");
    const auto& p = bmb->GetConsensus();
    BOOST_REQUIRE(p.fBmbSubsidySchedule);
    BOOST_CHECK_EQUAL(p.nSubsidyHalvingInterval, 210000);
    const CAmount S = 25 * COIN / 8; // 3.125 BMB

    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, p), S);
    for (int h : {2, 3, 52501, 72379, 209999}) {
        BOOST_CHECK_EQUAL(GetBlockSubsidy(h, p), S);
        BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(h, 0, p), S);
    }
    // Height 2 boundary: 3.125 BMB allowed, +1 sat over the limit.
    BOOST_CHECK(!(S > GetBmbCoinbaseRewardLimit(2, 0, p)));
    BOOST_CHECK(S + 1 > GetBmbCoinbaseRewardLimit(2, 0, p));
    BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(2, 4321, p), S + 4321);
    BOOST_CHECK(S + 4321 + 1 > GetBmbCoinbaseRewardLimit(2, 4321, p));

    // Halvings every 210,000 blocks.
    BOOST_CHECK_EQUAL(GetBlockSubsidy(210000, p), S / 2);   // 1.5625
    BOOST_CHECK_EQUAL(GetBlockSubsidy(419999, p), S / 2);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(420000, p), S / 4);   // 0.78125
    BOOST_CHECK_EQUAL(GetBlockSubsidy(630000, p), S / 8);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(64 * 210000, p), 0);

    // Height 1 cap unchanged by the subsidy schedule.
    BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(1, 0, p), HEIGHT1_CAP);
    BOOST_CHECK_EQUAL(GetBmbCoinbaseRewardLimit(1, 99, p), HEIGHT1_CAP + 99);
}

BOOST_AUTO_TEST_CASE(other_chains_subsidy_unaffected_by_bmb_schedule)
{
    for (const char* chain : {"main", "test", "testnet4", "signet", "regtest"}) {
        const auto holder = BmbCreateChainParams(*m_node.args, chain);
        const auto& p = holder->GetConsensus();
        BOOST_CHECK_MESSAGE(!p.fBmbSubsidySchedule, chain);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(0, p), 50 * COIN);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(2, p), 50 * COIN);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(p.nSubsidyHalvingInterval, p), 25 * COIN);
    }
    const auto gnc = BmbCreateChainParams(*m_node.args, "gncnet");
    const auto& gp = gnc->GetConsensus();
    BOOST_CHECK(!gp.fBmbSubsidySchedule);
    BOOST_CHECK(gp.fAllowSubmitBlockSkipPoW);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(2, gp), 50 * COIN);
}

BOOST_AUTO_TEST_SUITE_END()
