#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""bmbnet submitblock still rejects high-hash (acceptance E2b).

Apply as: test/functional/feature_submitblock_pow_guard_bmbnet.py

Same rule as the gncnet companion: skip is bad-diffbits only. Hash PoW
is always checked. RPC only. No getblock/getblockheader/getdifficulty.
"""

from bmb_powutil import DIFF1_NBITS, assert_reject_reason, genesis_prev, make_successor
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


class SubmitBlockPoWGuardBmbnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "bmbnet"

    def run_test(self):
        node = self.nodes[0]
        prev = genesis_prev(node)
        assert_equal(prev["chain"], "bmbnet")
        assert_equal(prev["count"], 0)
        tip = prev["hash_hex"]

        self.log.info("E2b: bmbnet submitblock rejects high-hash even with skip on")
        block = make_successor(prev["hash_int"], prev["height"], prev["ntime"], nbits=DIFF1_NBITS, mine=False)
        result = node.submitblock(block.serialize().hex())
        assert_reject_reason(result, "high-hash", context="E2b-bmbnet")
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    SubmitBlockPoWGuardBmbnetTest(__file__).main()
