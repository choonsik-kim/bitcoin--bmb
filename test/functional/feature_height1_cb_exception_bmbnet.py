#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""bmbnet height-1 exemption and height-2 cap (acceptance C1, C4).

Apply as: test/functional/feature_height1_cb_exception_bmbnet.py

C1: bmbnet height 1, coinbase sum 19,687,503.125 BTC is not bad-cb-amount (pass).
    This is the observed passing amount, not a newly fixed cap (§3.2 H3).
C4: bmbnet height 2, coinbase > GetBlockSubsidy(2)+fees → bad-cb-amount.

These are coinbase-exemption tests, not PoW-skip tests (§15.3). Height-1/2
required nBits is 0x1d00ffff (powLimit), so Python solve() is not used.
Headers are deterministic; nNonce comes from FIXED_NONCES (no solve fallback).
A preceding high-hash probe (no mining) must be rejected as high-hash.

Do not call getblock/getblockheader/getdifficulty. After C1, build the next
block from the C1 object (hash_int, nTime) plus getbestblockhash/getblockcount.
"""

from bmb_powutil import (
    C1_SAT,
    C_OVERSIZE_SAT,
    DIFF1_NBITS,
    apply_fixed_nonce,
    assert_reject_reason,
    build_cb_block,
    case_ntime,
    genesis_prev,
    make_successor,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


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
        genesis_time = prev["mediantime"]

        self.log.info("Height-1 required nBits 0x1d00ffff: unsolved header must be high-hash")
        # Probe uses a distinct ntime (genesis MTP, offset 0) and is not mined.
        probe = make_successor(prev["hash_int"], 1, genesis_time, nbits=DIFF1_NBITS, mine=False)
        probe_result = node.submitblock(probe.serialize().hex())
        assert_reject_reason(probe_result, "high-hash", context="C1-nBits-probe")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)

        self.log.info("C1: height-1 coinbase of 19,687,503.125 BTC must pass (fixed nonce, 0x1d00ffff)")
        c1_block = build_cb_block(
            hashprev=prev["hash_int"],
            height=1,
            ntime=case_ntime(genesis_time, "C1"),
            nbits=DIFF1_NBITS,
            value_sat=C1_SAT,
        )
        apply_fixed_nonce(c1_block, "C1")
        result = node.submitblock(c1_block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C1: 0x1d00ffff header was rejected as bad-diffbits; "
                "height-1 required nBits is not 0x1d00ffff: %r" % (result,)
            )
            assert "high-hash" not in result, "C1: fixed-nonce 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_equal(result, None)
        assert_equal(node.getblockcount(), 1)
        assert_equal(node.getbestblockhash(), c1_block.hash_hex)

        self.log.info("C4: height-2 coinbase above subsidy+fees must be bad-cb-amount")
        tip_hash = node.getbestblockhash()
        assert_equal(tip_hash, c1_block.hash_hex)
        height = node.getblockcount() + 1
        assert_equal(height, 2)
        assert_equal(case_ntime(genesis_time, "C4"), c1_block.nTime + 1)
        c4_block = build_cb_block(
            hashprev=c1_block.hash_int,
            height=height,
            ntime=c1_block.nTime + 1,
            nbits=DIFF1_NBITS,
            value_sat=C_OVERSIZE_SAT,
        )
        apply_fixed_nonce(c4_block, "C4")
        result = node.submitblock(c4_block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C4: 0x1d00ffff header was rejected as bad-diffbits (not a coinbase failure): %r" % (result,)
            )
            assert "high-hash" not in result, "C4: fixed-nonce 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_reject_reason(result, "bad-cb-amount", context="C4")
        assert_equal(node.getbestblockhash(), c1_block.hash_hex)
        assert_equal(node.getblockcount(), 1)


if __name__ == "__main__":
    Height1CbExceptionBmbnetTest(__file__).main()
