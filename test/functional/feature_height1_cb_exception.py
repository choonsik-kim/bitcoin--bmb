#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""Height-1 coinbase exemption is off on default chains (acceptance C2, regtest).

Apply as: test/functional/feature_height1_cb_exception.py

C2: main, testnet3, testnet4, signet, regtest, height 1, coinbase > that
    chain's subsidy (all of these have height-1 subsidy 50 BTC) → bad-cb-amount.
This file locks the regtest case (runnable without a custom chain; §14 says
functional may stay on regtest, same 50 BTC cap). testnet4 flag and height-1
amount are in src/test/bmb_isolation_tests.cpp (c2_testnet4_height1_subsidy_is_50).

Not a PoW-skip test. The height-1 block is mined to regtest's required
nBits (create_block default 0x207fffff), not 0x1d00ffff — claiming
difficulty 1 here would be nBits ≠ DAA and would hit bad-diffbits first.

C1 (bmbnet pass) and C3 (gncnet reject) / C4 (bmbnet height 2) are in the
companion files for those chains. No getblock/getblockheader/getdifficulty.
"""

from bmb_powutil import assert_reject_reason, genesis_prev, set_coinbase_value
from test_framework.blocktools import REGTEST_N_BITS, create_block, create_coinbase
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

# 50 BTC + 1 sat — strictly above the height-1 subsidy on main/gnc-shared and
# also on upstream regtest (first halving is at 150, so height 1 is still 50).
OVERSIZE_SAT = 50 * 100_000_000 + 1


class Height1CbExceptionRegtestTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        node = self.nodes[0]
        prev = genesis_prev(node)
        assert_equal(prev["count"], 0)

        coinbase = set_coinbase_value(create_coinbase(1), OVERSIZE_SAT)
        # Default nBits is REGTEST_N_BITS (required on this chain). Mine so the
        # reject reason is the coinbase amount, not high-hash or bad-diffbits.
        block = create_block(prev["hash_int"], coinbase, ntime=prev["ntime"])
        assert_equal(block.nBits, REGTEST_N_BITS)
        block.solve()

        result = node.submitblock(block.serialize().hex())
        if isinstance(result, str):
            assert "high-hash" not in result, "C2: mined regtest bits rejected as high-hash: %r" % (result,)
            assert "bad-diffbits" not in result, "C2: mined regtest bits rejected as bad-diffbits: %r" % (result,)
        assert_reject_reason(result, "bad-cb-amount", context="C2")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    Height1CbExceptionRegtestTest(__file__).main()
