#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""bmbnet height-1 exemption and height-2 cap (acceptance C1, C4).

Apply as: test/functional/feature_height1_cb_exception_bmbnet.py

C1: bmbnet height 1, coinbase sum 19,687,503.125 BTC is not bad-cb-amount (pass).
    This is the observed passing amount, not a newly fixed cap (§3.2 H3).
C4: bmbnet height 2, coinbase > GetBlockSubsidy(2)+fees → bad-cb-amount.

These are coinbase-exemption tests, not PoW-skip tests (§15.3). Height-1/2
blocks are mined to 0x1d00ffff so the hash meets the claimed (and, per the
source formula, required) nBits. A preceding high-hash probe must be rejected
as high-hash, which is the in-test confirmation that height-1 claimed bits
0x1d00ffff are subject to hash PoW. If a solved 0x1d00ffff C1 block is
rejected as bad-diffbits, the required-nBits assumption is wrong and the
test fails.

Do not call getblock/getblockheader/getdifficulty. After C1, build the next
block from the C1 object (hash_int, nTime) plus getbestblockhash/getblockcount.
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

COIN = 100_000_000
# 19,687,503.125 BTC
C1_SAT = 1_968_750_312_500_000
# bmbnet has no gnc schedule: GetBlockSubsidy(2) is the Bitcoin 50 BTC. fees=0.
C4_OVERSIZE_SAT = 50 * COIN + 1


class Height1CbExceptionBmbnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "bmbnet"

    def run_test(self):
        node = self.nodes[0]
        prev = genesis_prev(node)
        assert_equal(prev["chain"], "bmbnet")
        assert_equal(prev["count"], 0)

        self.log.info("Height-1 required nBits 0x1d00ffff: unsolved header must be high-hash")
        probe = make_successor(prev["hash_int"], 1, prev["ntime"], nbits=DIFF1_NBITS, mine=False)
        probe_result = node.submitblock(probe.serialize().hex())
        assert_reject_reason(probe_result, "high-hash", context="C1-nBits-probe")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)

        self.log.info("C1: height-1 coinbase of 19,687,503.125 BTC must pass (mined 0x1d00ffff)")
        coinbase = set_coinbase_value(create_coinbase(1), C1_SAT)
        c1_block = make_successor(
            prev["hash_int"], 1, prev["ntime"] + 1, nbits=DIFF1_NBITS, mine=True, coinbase=coinbase
        )
        result = node.submitblock(c1_block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C1: solved 0x1d00ffff was rejected as bad-diffbits; "
                "height-1 required nBits is not 0x1d00ffff: %r" % (result,)
            )
            assert "high-hash" not in result, "C1: solved 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_equal(result, None)
        assert_equal(node.getblockcount(), 1)
        assert_equal(node.getbestblockhash(), c1_block.hash_hex)

        self.log.info("C4: height-2 coinbase above subsidy+fees must be bad-cb-amount")
        tip_hash = node.getbestblockhash()
        assert_equal(tip_hash, c1_block.hash_hex)
        height = node.getblockcount() + 1
        assert_equal(height, 2)
        coinbase = set_coinbase_value(create_coinbase(height), C4_OVERSIZE_SAT)
        c4_block = make_successor(
            c1_block.hash_int,
            height,
            c1_block.nTime + 1,
            nbits=DIFF1_NBITS,
            mine=True,
            coinbase=coinbase,
        )
        result = node.submitblock(c4_block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C4: solved 0x1d00ffff was rejected as bad-diffbits (not a coinbase failure): %r" % (result,)
            )
            assert "high-hash" not in result, "C4: solved 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_reject_reason(result, "bad-cb-amount", context="C4")
        assert_equal(node.getbestblockhash(), c1_block.hash_hex)
        assert_equal(node.getblockcount(), 1)


if __name__ == "__main__":
    Height1CbExceptionBmbnetTest(__file__).main()
