#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""bmbnet height-1 exemption and height-2 cap (acceptance C1, C4).

Apply as: test/functional/feature_height1_cb_exception_bmbnet.py

C1: bmbnet height 1, coinbase sum 19,687,503.125 BTC is not bad-cb-amount (pass).
    This is the observed passing amount, not a newly fixed cap (§3.2 H3).
C4: bmbnet height 2, coinbase > GetBlockSubsidy(2)+fees → bad-cb-amount.

Requires chain name "bmbnet". submitblock may depend on the provisional PoW
skip flag (user-unknown on bmbnet). Blocks are solved anyway when possible.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

COIN = 100_000_000
# 19,687,503.125 BTC
C1_SAT = 1_968_750_312_500_000
# bmbnet has no gnc schedule: GetBlockSubsidy(2) is the Bitcoin 50 BTC. fees=0.
C4_OVERSIZE_SAT = 50 * COIN + 1


def _set_coinbase_value(coinbase, value_sat):
    for txout in coinbase.vout:
        txout.nValue = 0
    coinbase.vout[-1].nValue = value_sat
    # CTransaction has no rehash(); txid is a serialize-backed property.
    return coinbase


class Height1CbExceptionBmbnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "bmbnet"

    def _submit_next(self, value_sat):
        node = self.nodes[0]
        tip_hash = node.getbestblockhash()
        tip = node.getblock(tip_hash)
        height = tip["height"] + 1
        coinbase = _set_coinbase_value(create_coinbase(height), value_sat)
        # ntime is keyword-only. create_block already sets hashMerkleRoot from
        # the modified coinbase. CBlock.solve() increments nNonce; it does not raise.
        # skip-PoW may still allow C1/C4 if nBits is not the chain's required bits.
        # Do not drop the amount asserts.
        block = create_block(int(tip_hash, 16), coinbase, ntime=tip["time"] + 1)
        block.solve()
        return node.submitblock(block.serialize().hex()), tip_hash

    def run_test(self):
        node = self.nodes[0]
        info = node.getblockchaininfo()
        assert_equal(info["chain"], "bmbnet")
        assert_equal(node.getblockcount(), 0)

        self.log.info("C1: height-1 coinbase of 19,687,503.125 BTC must pass")
        result, _ = self._submit_next(C1_SAT)
        assert_equal(result, None)
        assert_equal(node.getblockcount(), 1)

        self.log.info("C4: height-2 coinbase above subsidy+fees must be bad-cb-amount")
        result, tip = self._submit_next(C4_OVERSIZE_SAT)
        assert result is not None, 'submitblock accepted a block that must be rejected, result=%r' % (result,)
        if isinstance(result, str):
            assert "bad-cb-amount" in result, result
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 1)


if __name__ == "__main__":
    Height1CbExceptionBmbnetTest(__file__).main()
