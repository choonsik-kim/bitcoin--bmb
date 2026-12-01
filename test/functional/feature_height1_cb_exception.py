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
Current feat exempts height 1 on every chain, so this test is expected to
FAIL until U4.

C1 (bmbnet pass) and C3 (gncnet reject) / C4 (bmbnet height 2) are in the
companion files for those chains.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

# 50 BTC + 1 sat — strictly above the height-1 subsidy on main/gnc-shared and
# also on upstream regtest (first halving is at 150, so height 1 is still 50).
OVERSIZE_SAT = 50 * 100_000_000 + 1


def submit_height1_with_value(node, value_sat):
    tip_hash = node.getbestblockhash()
    tip = node.getblock(tip_hash)
    assert_equal(tip["height"], 0)
    coinbase = create_coinbase(1)
    # Standard create_coinbase uses a single spendable output (index 1 may be
    # the value-bearing vout; rewrite every output value so the sum is exact).
    # Keep one value-bearing output to avoid zero-sum residuals.
    for txout in coinbase.vout:
        txout.nValue = 0
    coinbase.vout[-1].nValue = value_sat
    # CTransaction has no rehash(); txid is a serialize-backed property.
    # create_block sets hashMerkleRoot from this modified coinbase. ntime is keyword-only.
    block = create_block(int(tip_hash, 16), coinbase, ntime=tip["time"] + 1)
    block.solve()
    return node.submitblock(block.serialize().hex()), tip_hash


class Height1CbExceptionRegtestTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        node = self.nodes[0]
        assert_equal(node.getblockcount(), 0)
        result, genesis = submit_height1_with_value(node, OVERSIZE_SAT)
        # C2: must be rejected as a coinbase-amount failure, tip stays genesis.
        # Exact RPC string is not in the spec; prefer a reject reason that
        # identifies bad-cb-amount when the string is present.
        assert result is not None, 'submitblock accepted a block that must be rejected, result=%r' % (result,)
        if isinstance(result, str):
            assert "bad-cb-amount" in result, result
        assert_equal(node.getbestblockhash(), genesis)
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    Height1CbExceptionRegtestTest(__file__).main()
