#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""gncnet has no height-1 coinbase exemption (acceptance C3).

Apply as: test/functional/feature_height1_cb_exception_gncnet.py

C3: gncnet height 1, coinbase > 50 BTC → bad-cb-amount.
Current feat exempts height 1 on every chain, so this test is expected to
FAIL until U4. Requires chain name "gncnet". E2 skip-PoW may be used to
submit an otherwise valid header.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

OVERSIZE_SAT = 50 * 100_000_000 + 1


class Height1CbExceptionGncnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "gncnet"

    def run_test(self):
        node = self.nodes[0]
        info = node.getblockchaininfo()
        assert_equal(info["chain"], "gncnet")
        assert_equal(node.getblockcount(), 0)

        tip_hash = node.getbestblockhash()
        tip = node.getblock(tip_hash)
        coinbase = create_coinbase(1)
        for txout in coinbase.vout:
            txout.nValue = 0
        coinbase.vout[-1].nValue = OVERSIZE_SAT
        coinbase.rehash()
        block = create_block(int(tip_hash, 16), coinbase, tip["time"] + 1)
        try:
            block.solve()
        except Exception:
            block.rehash()

        result = node.submitblock(block.serialize().hex())
        assert result is not None, 'submitblock accepted a block that must be rejected, result=%r' % (result,)
        if isinstance(result, str):
            assert "bad-cb-amount" in result, result
        assert_equal(node.getbestblockhash(), tip_hash)
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    Height1CbExceptionGncnetTest(__file__).main()
