// Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
// header with the tree's usual license notice.
//
// Apply as: src/test/gncnet_subsidy_tests.cpp
// Covers acceptance A1–A18, B1–B5, issuance-table boundaries
// (boundary-1, boundary, boundary+1), and flag-off isolation.
// Spec is the source of truth. Do not weaken assertions to match current
// GetBlockSubsidy (50*COIN >> (nHeight/210000) only).

#include <boost/test/unit_test.hpp>

#include <chainparams.h>
#include <consensus/amount.h>
#include <consensus/params.h>
#include <test/bmb_test_chains.h>
#include <test/util/setup_common.h>
#include <validation.h>

#include <string>
#include <vector>

BOOST_FIXTURE_TEST_SUITE(gncnet_subsidy_tests, BasicTestingSetup)

static const Consensus::Params& GncConsensus(const std::unique_ptr<const CChainParams>& holder)
{
    return holder->GetConsensus();
}

static std::unique_ptr<const CChainParams> GncParams(const BasicTestingSetup& self)
{
    return BmbCreateChainParams(*self.m_node.args, "gncnet");
}

static std::unique_ptr<const CChainParams> NamedParams(const BasicTestingSetup& self, const std::string& chain)
{
    return BmbCreateChainParams(*self.m_node.args, chain);
}

// sat values from the spec (BTC * COIN, COIN = 100000000).
static constexpr CAmount SAT_50 = 50 * COIN;             // 5 000 000 000
static constexpr CAmount SAT_25 = 25 * COIN;             // 2 500 000 000
static constexpr CAmount SAT_12_5 = 1250000000;          // 12.5 BTC
static constexpr CAmount SAT_6_25 = 625000000;           // 6.25 BTC
static constexpr CAmount SAT_3_125 = 312500000;          // 3.125 BTC (A16)
static constexpr CAmount SAT_2000 = 200000000000;        // 2000 BTC
static constexpr CAmount SAT_20000 = 2000000000000;      // 20000 BTC

struct SubsidyCase {
    int height;
    CAmount expected;
    const char* id;
};

// Determined gncnet schedule, including every table/user boundary and ±1,
// plus Bitcoin pre-fork halving ±1 (function: 비트코인_반감기 for h < 556760).
static const SubsidyCase GNC_DETERMINED[] = {
    // A1 and pre-fork Bitcoin halvings
    {0, SAT_50, "A1"},
    {1, SAT_50, "pre-fork h=1"},
    {209999, SAT_50, "btc-halving-1 minus"},
    {210000, SAT_25, "A2"},
    {210001, SAT_25, "btc-halving-1 plus"},
    {419999, SAT_25, "btc-halving-2 minus"},
    {420000, SAT_12_5, "btc-halving-2"},
    {420001, SAT_12_5, "btc-halving-2 plus"},
    {556758, SAT_12_5, "fork minus-2"},
    {556759, SAT_12_5, "A3 fork-1"},
    // 556760–560999 → 2000 (table)
    {556760, SAT_2000, "A4 fork / table start"},
    {556761, SAT_2000, "fork plus"},
    {558880, SAT_2000, "first-band interior"},
    {560999, SAT_2000, "A5 band1 end"},
    // 561000–629999 → 12.5 (table)
    {561000, SAT_12_5, "A6 band2 start"},
    {561001, SAT_12_5, "band2 plus"},
    {629999, SAT_12_5, "A7 band2 end"},
    // 630000–672677 → 6.25 (table)
    {630000, SAT_6_25, "A8 band3 start"},
    {630001, SAT_6_25, "band3 plus"},
    {672677, SAT_6_25, "A9 exception minus"},
    // 672678–673176 → 20000 (table exception, 499 blocks)
    {672678, SAT_20000, "A10 exception start"},
    {672679, SAT_20000, "exception plus"},
    {673176, SAT_20000, "A11 exception end"},
    // 673177–791000 → 6.25 (table, table ends at 791000)
    {673177, SAT_6_25, "A12 after exception"},
    {673178, SAT_6_25, "after exception plus"},
    {791000, SAT_6_25, "A13 table end"},
    // 791001–839999 → 6.25 (user-specified, outside table)
    {791001, SAT_6_25, "A14 user-specified"},
    {791002, SAT_6_25, "A14 plus"},
    {839999, SAT_6_25, "A15 last 6.25"},
    // 840000–1049999 → 3.125 (user-specified, outside table)
    {840000, SAT_3_125, "A16 user halving"},
    {840001, SAT_3_125, "A16 plus"},
    {859697, SAT_3_125, "A17 legacy tip"},
    {1049999, SAT_3_125, "A18 minus / last determined"},
};

BOOST_AUTO_TEST_CASE(gncnet_schedule_flags_present)
{
    const auto holder = GncParams(*this);
    const auto& p = GncConsensus(holder);
    BOOST_CHECK_MESSAGE(p.fGncSubsidySchedule, "gncnet must set fGncSubsidySchedule=true");
    BOOST_CHECK_EQUAL(p.nGncForkHeight, 556760);
}

BOOST_AUTO_TEST_CASE(gncnet_subsidy_determined_heights)
{
    const auto holder = GncParams(*this);
    const auto& p = GncConsensus(holder);
    BOOST_REQUIRE(p.fGncSubsidySchedule);

    for (const auto& c : GNC_DETERMINED) {
        const CAmount got = GetBlockSubsidy(c.height, p);
        BOOST_CHECK_MESSAGE(got == c.expected,
                            std::string(c.id) + " height=" + std::to_string(c.height) +
                                " expected " + std::to_string(c.expected) +
                                " sat, got " + std::to_string(got) + " sat");
    }
}

// A18 / §5.1 / §13.1 / §14:
// GetBlockSubsidy(CAmount) is unchanged and cannot express the failure.
// Do not treat whatever CAmount it returns at h>=1050000 as a pass or as a
// valid subsidy (including 1.5625, 3.125, or 0). The required reject path is
// Chainstate::ConnectBlock: if (fGncSubsidySchedule && nHeight >= 1050000)
// then state.Invalid(..., "gnc-subsidy-undetermined", ...).
// Optional helper named in §13.1 (name may change if intent matches):
//   bool IsGncSubsidyDetermined(int nHeight, const Consensus::Params&);
//   flag off → true; flag on → true iff nHeight < 1050000.
// 1049999 = 3.125 remains in GNC_DETERMINED (GetBlockSubsidy).
BOOST_AUTO_TEST_CASE(a18_is_gnc_subsidy_determined)
{
    const auto gnc = GncParams(*this);
    const auto& gp = GncConsensus(gnc);
    BOOST_REQUIRE(gp.fGncSubsidySchedule);

    BOOST_CHECK(IsGncSubsidyDetermined(1049999, gp));
    BOOST_CHECK(!IsGncSubsidyDetermined(1050000, gp));
    BOOST_CHECK(!IsGncSubsidyDetermined(1050001, gp));
    BOOST_CHECK(IsGncSubsidyDetermined(0, gp));
    BOOST_CHECK(IsGncSubsidyDetermined(859697, gp));

    // Flag off: determined at every height, including 1050000 (Bitcoin formula).
    for (const std::string& chain : {"main", "bmbnet", "regtest"}) {
        const auto holder = NamedParams(*this, chain);
        const auto& p = holder->GetConsensus();
        BOOST_REQUIRE(!p.fGncSubsidySchedule);
        BOOST_CHECK_MESSAGE(IsGncSubsidyDetermined(1050000, p),
                            chain + " flag-off must be determined at 1050000");
        BOOST_CHECK(IsGncSubsidyDetermined(1050001, p));
    }
}

// ConnectBlock is the required A18 path (§13.1). A full chain at height
// 1050000 is not built here. The unit contract is IsGncSubsidyDetermined
// (above) plus this reminder of the reject reason that ConnectBlock must use.
// Do not invent another hook name. Do not feed GetBlockSubsidy(1050000) in as
// the coinbase cap at these heights.
BOOST_AUTO_TEST_CASE(a18_connectblock_reject_reason)
{
    const auto gnc = GncParams(*this);
    const auto& gp = GncConsensus(gnc);
    BOOST_REQUIRE(gp.fGncSubsidySchedule);
    for (const int height : {1050000, 1050001}) {
        BOOST_CHECK_MESSAGE(
            !IsGncSubsidyDetermined(height, gp),
            "A18: ConnectBlock must reject gncnet height " + std::to_string(height) +
                " with reason gnc-subsidy-undetermined (not a GetBlockSubsidy CAmount cap)");
    }
    // 1049999 is determined; ConnectBlock uses GetBlockSubsidy = 3.125 * COIN.
    BOOST_CHECK(IsGncSubsidyDetermined(1049999, gp));
    BOOST_CHECK_EQUAL(GetBlockSubsidy(1049999, gp), SAT_3_125);
}

BOOST_AUTO_TEST_CASE(b_flag_off_and_b1_b3)
{
    for (const std::string& chain : BmbDefaultChainNames()) {
        const auto holder = NamedParams(*this, chain);
        BOOST_CHECK_MESSAGE(!holder->GetConsensus().fGncSubsidySchedule,
                            chain + " must leave fGncSubsidySchedule false");
    }
    {
        const auto bmb = NamedParams(*this, "bmbnet");
        BOOST_CHECK(!bmb->GetConsensus().fGncSubsidySchedule);
    }

    // B1 / B3: main, testnet3, testnet4, signet. Not regtest (§5.2, §14).
    // bmbnet left this group in stage 2 (3.125 BMB schedule); checked separately below.
    for (const std::string& chain : BmbHalving210000ChainNames()) {
        if (chain == "bmbnet") continue;
        const auto holder = NamedParams(*this, chain);
        const auto& p = holder->GetConsensus();
        BOOST_CHECK_MESSAGE(GetBlockSubsidy(0, p) == SAT_50, chain + " B3 height 0");
        BOOST_CHECK_MESSAGE(GetBlockSubsidy(210000, p) == SAT_25, chain + " B3 height 210000");
        BOOST_CHECK_MESSAGE(GetBlockSubsidy(556760, p) == SAT_12_5,
                            chain + " B1 height 556760 must be 12.5 BTC, not gnc 2000");
        BOOST_CHECK_NE(GetBlockSubsidy(556760, p), SAT_2000);
    }
    {
        const auto bmb = NamedParams(*this, "bmbnet");
        const auto& p = bmb->GetConsensus();
        BOOST_REQUIRE(p.fBmbSubsidySchedule);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(0, p), SAT_3_125);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(209999, p), SAT_3_125);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(210000, p), SAT_3_125 / 2);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(556760, p), SAT_3_125 / 4);
        BOOST_CHECK_NE(GetBlockSubsidy(556760, p), SAT_2000);
    }
}

BOOST_AUTO_TEST_CASE(b2_height_672678_is_6_25)
{
    // §14: previous "12.5" wording was a typo. Exact amount is 6.25 BTC.
    // gncnet 672678 is A10=20000, not B2.
    BOOST_CHECK_EQUAL(GetBlockSubsidy(672678, GncConsensus(GncParams(*this))), SAT_20000);

    for (const std::string& chain : BmbHalving210000ChainNames()) {
        if (chain == "bmbnet") continue; // stage 2: bmbnet uses the 3.125 BMB schedule
        const auto holder = NamedParams(*this, chain);
        const CAmount got = GetBlockSubsidy(672678, holder->GetConsensus());
        BOOST_CHECK_MESSAGE(got == SAT_6_25,
                            chain + " B2 height 672678 expected 625000000 sat, got " +
                                std::to_string(got));
        BOOST_CHECK_NE(got, SAT_20000);
    }
}

BOOST_AUTO_TEST_CASE(b4_regtest_halving_interval_150)
{
    const auto holder = NamedParams(*this, "regtest");
    const auto& p = holder->GetConsensus();
    BOOST_REQUIRE(!p.fGncSubsidySchedule);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, p), SAT_50);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(149, p), SAT_50);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(150, p), SAT_25);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(299, p), SAT_25);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(300, p), SAT_12_5);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(449, p), SAT_12_5);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(450, p), SAT_6_25);
}

BOOST_AUTO_TEST_CASE(b5_regtest_already_zero)
{
    const auto holder = NamedParams(*this, "regtest");
    const auto& p = holder->GetConsensus();
    for (const int height : {4950, 210000, 556760, 672678}) {
        BOOST_CHECK_MESSAGE(GetBlockSubsidy(height, p) == 0,
                            "B5 regtest height " + std::to_string(height) + " must be 0");
    }
}

BOOST_AUTO_TEST_CASE(b_flag_off_not_gnc_exception_amounts)
{
    // Isolation: flag-off chains (including regtest) never pay the gnc table
    // exception amounts. Exact values are in B1/B2/B5.
    std::vector<std::string> chains = BmbDefaultChainNames();
    chains.push_back("bmbnet");
    for (const std::string& chain : chains) {
        const auto holder = NamedParams(*this, chain);
        BOOST_CHECK(!holder->GetConsensus().fGncSubsidySchedule);
        BOOST_CHECK_NE(GetBlockSubsidy(556760, holder->GetConsensus()), SAT_2000);
        BOOST_CHECK_NE(GetBlockSubsidy(672678, holder->GetConsensus()), SAT_20000);
    }
}

BOOST_AUTO_TEST_CASE(bmbnet_uses_bmb_schedule_not_gnc)
{
    // Stage 2: bmbnet subsidy = 3.125 BMB >> (nHeight / 210000), not the Bitcoin or gnc schedule.
    const auto holder = NamedParams(*this, "bmbnet");
    const auto& p = holder->GetConsensus();
    BOOST_CHECK(!p.fGncSubsidySchedule);
    BOOST_REQUIRE(p.fBmbSubsidySchedule);
    BOOST_CHECK_EQUAL(p.nSubsidyHalvingInterval, 210000);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, p), SAT_3_125);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(2, p), SAT_3_125);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(209999, p), SAT_3_125);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(210000, p), SAT_3_125 / 2);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(419999, p), SAT_3_125 / 2);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(420000, p), SAT_3_125 / 4);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(556759, p), SAT_3_125 / 4);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(556760, p), SAT_3_125 / 4);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(672678, p), SAT_3_125 / 8); // not A10, not B2
    BOOST_CHECK_NE(GetBlockSubsidy(672678, p), SAT_20000);
}

BOOST_AUTO_TEST_SUITE_END()
