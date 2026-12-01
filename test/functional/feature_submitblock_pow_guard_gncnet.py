#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""gncnet submitblock still rejects high-hash (acceptance E2b).

Apply as: test/functional/feature_submitblock_pow_guard_gncnet.py

§15 (A): fAllowSubmitBlockSkipPoW on gncnet skips bad-diffbits only.
A height-1 header that claims 0x1d00ffff but whose hash exceeds that
target must be rejected as high-hash. Do not expect an unmined
0x1A01A53D header to be accepted. E2a (valid hash, nBits ≠ DAA) is
unit-priority: at height 1 the required bits are already difficulty 1,
so a easier-valid claimed nBits is not available here.

RPC only (no P2P): MAGIC_BYTES has no gncnet entry. No getblock/
getblockheader/getdifficulty.
"""

from bmb_powutil import DIFF1_NBITS, assert_reject_reason, genesis_prev, make_successor
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


class SubmitBlockPoWGuardGncnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "gncnet"

    def run_test(self):
        node = self.nodes[0]
        prev = genesis_prev(node)
        assert_equal(prev["chain"], "gncnet")
        assert_equal(prev["count"], 0)
        tip = prev["hash_hex"]

        self.log.info("E2b: gncnet submitblock rejects high-hash even with skip on")
        block = make_successor(prev["hash_int"], prev["height"], prev["ntime"], nbits=DIFF1_NBITS, mine=False)
        result = node.submitblock(block.serialize().hex())
        # This reject reason also confirms the node checks the hash against
        # claimed 0x1d00ffff (height-1 required bits, §15.3).
        assert_reject_reason(result, "high-hash", context="E2b-gncnet")
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    SubmitBlockPoWGuardGncnetTest(__file__).main()
