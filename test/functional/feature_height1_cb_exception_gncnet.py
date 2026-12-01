#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""gncnet has no height-1 coinbase exemption (acceptance C3).

Apply as: test/functional/feature_height1_cb_exception_gncnet.py

C3: gncnet height 1, coinbase > 50 BTC → bad-cb-amount.
Not a PoW-skip test. The height-1 block is mined to 0x1d00ffff.
A preceding unsolved 0x1d00ffff probe must be high-hash (confirms hash
PoW against those claimed bits). The C3 reject reason must be
bad-cb-amount, not high-hash or bad-diffbits.

RPC only. No getblock/getblockheader/getdifficulty.
"""

from bmb_powutil import (
    DIFF1_NBITS,
    assert_reject_reason,
    genesis_prev,
    make_successor,
    set_coinbase_value,
)
from test_framework.blocktools import create_coinbase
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
        prev = genesis_prev(node)
        assert_equal(prev["chain"], "gncnet")
        assert_equal(prev["count"], 0)

        self.log.info("Height-1 required nBits 0x1d00ffff: unsolved header must be high-hash")
        probe = make_successor(prev["hash_int"], 1, prev["ntime"], nbits=DIFF1_NBITS, mine=False)
        probe_result = node.submitblock(probe.serialize().hex())
        assert_reject_reason(probe_result, "high-hash", context="C3-nBits-probe")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)

        self.log.info("C3: height-1 coinbase above 50 BTC must be bad-cb-amount (mined 0x1d00ffff)")
        coinbase = set_coinbase_value(create_coinbase(1), OVERSIZE_SAT)
        block = make_successor(
            prev["hash_int"], 1, prev["ntime"] + 1, nbits=DIFF1_NBITS, mine=True, coinbase=coinbase
        )
        result = node.submitblock(block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C3: solved 0x1d00ffff was rejected as bad-diffbits; "
                "height-1 required nBits is not 0x1d00ffff: %r" % (result,)
            )
            assert "high-hash" not in result, "C3: solved 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_reject_reason(result, "bad-cb-amount", context="C3")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    Height1CbExceptionGncnetTest(__file__).main()
