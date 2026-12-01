#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""gncnet has no height-1 coinbase exemption (acceptance C3).

Apply as: test/functional/feature_height1_cb_exception_gncnet.py

C3: gncnet height 1, coinbase > 50 BTC → bad-cb-amount.
Not a PoW-skip test. Required nBits is 0x1d00ffff; Python solve() is not used.
A fixed nonce from FIXED_NONCES is applied (no solve fallback). A preceding
unsolved 0x1d00ffff probe must be high-hash. The C3 reject reason must be
bad-cb-amount, not high-hash or bad-diffbits.

RPC only. No getblock/getblockheader/getdifficulty.
"""

from bmb_powutil import (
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
        genesis_time = prev["mediantime"]

        self.log.info("Height-1 required nBits 0x1d00ffff: unsolved header must be high-hash")
        probe = make_successor(prev["hash_int"], 1, genesis_time, nbits=DIFF1_NBITS, mine=False)
        probe_result = node.submitblock(probe.serialize().hex())
        assert_reject_reason(probe_result, "high-hash", context="C3-nBits-probe")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)

        self.log.info("C3: height-1 coinbase above 50 BTC must be bad-cb-amount (fixed nonce, 0x1d00ffff)")
        block = build_cb_block(
            hashprev=prev["hash_int"],
            height=1,
            ntime=case_ntime(genesis_time, "C3"),
            nbits=DIFF1_NBITS,
            value_sat=C_OVERSIZE_SAT,
        )
        apply_fixed_nonce(block, "C3")
        result = node.submitblock(block.serialize().hex())
        if isinstance(result, str):
            assert "bad-diffbits" not in result, (
                "C3: 0x1d00ffff header was rejected as bad-diffbits; "
                "height-1 required nBits is not 0x1d00ffff: %r" % (result,)
            )
            assert "high-hash" not in result, "C3: fixed-nonce 0x1d00ffff was rejected as high-hash: %r" % (result,)
        assert_reject_reason(result, "bad-cb-amount", context="C3")
        assert_equal(node.getbestblockhash(), prev["hash_hex"])
        assert_equal(node.getblockcount(), 0)


if __name__ == "__main__":
    Height1CbExceptionGncnetTest(__file__).main()
