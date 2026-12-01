#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""gncnet submitblock uses check_pow=false (acceptance E2, provisional).

Apply as: test/functional/feature_submitblock_pow_guard_gncnet.py

Requires the functional framework to accept chain name "gncnet" (confirm).
A height-1 block with wrong nBits/PoW must not be rejected for PoW (the skip
path). Other validity failures are not a substitute for this assertion.

bmbnet fAllowSubmitBlockSkipPoW temporary default true is asserted in
src/test/bmb_isolation_tests.cpp (not as a final user-approved consensus rule).
This file covers gncnet E2 only.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


class SubmitBlockPoWGuardGncnetTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        # Confirm: framework chain attribute / -chain=gncnet / -gncnet.
        self.chain = "gncnet"

    def run_test(self):
        node = self.nodes[0]
        info = node.getblockchaininfo()
        assert_equal(info["chain"], "gncnet")
        assert_equal(node.getblockcount(), 0)

        tip_hash = node.getbestblockhash()
        tip = node.getblock(tip_hash)
        # Height 1 on gncnet is still the pre-fork Bitcoin subsidy (50 BTC).
        # create_block(hashprev, coinbase, *, ntime=...): ntime is keyword-only.
        # CBlock has no rehash(); hash_int/hash_hex are computed from the header.
        block = create_block(int(tip_hash, 16), create_coinbase(1), ntime=tip["time"] + 1)
        block.nBits = 0x1A01A53D

        result = node.submitblock(block.serialize().hex())
        # E2: check_pow=false path. The block must not be rejected for PoW /
        # bad-diffbits / high-hash. Acceptance (result is None and tip moves)
        # is the strict candidate while the skip flag is provisionally true.
        # If another non-PoW rule rejects the block, that is a different
        # failure and must not be papered over by weakening this assert.
        assert_equal(result, None)
        assert_equal(node.getblockcount(), 1)


if __name__ == "__main__":
    SubmitBlockPoWGuardGncnetTest(__file__).main()
