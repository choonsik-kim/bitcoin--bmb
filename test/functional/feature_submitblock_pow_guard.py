#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""Default-chain submitblock / P2P PoW isolation (acceptance E1a, E1b, E3).

Apply as: test/functional/feature_submitblock_pow_guard.py

E1a: regtest submitblock, hash exceeds the claimed nBits target → high-hash.
     Claimed nBits is 0x1d00ffff (difficulty 1): regtest's required bits
     (0x207fffff) are too easy to find a high-hash against in practice.
     CheckBlockHeader runs before nBits/DAA contrast, so high-hash is still
     the expected reject reason.
E1b: regtest submitblock, hash meets claimed 0x1d00ffff but nBits ≠ DAA
     (required 0x207fffff) → bad-diffbits.
E3:  P2P on regtest checks both: high-hash (E3-hash) and bad-diffbits (E3-nBits).
     A misbehaving peer may disconnect; use send_without_ping.

Do not pass a case with an unmined 0x1A01A53D header. Do not call
getblock/getblockheader/getdifficulty. gncnet/bmbnet cases are in the
companion scripts (E2b only; E2a is unit-priority).
"""

from bmb_powutil import DIFF1_NBITS, assert_reject_reason, genesis_prev, make_successor
from test_framework.messages import msg_block
from test_framework.p2p import P2PInterface
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


class SubmitBlockPoWGuardTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        node = self.nodes[0]
        # All cases here are rejected, so the tip stays genesis. Build each
        # successor from genesis without nBits→target RPCs.
        prev = genesis_prev(node)
        assert_equal(prev["count"], 0)
        tip = prev["hash_hex"]

        self.log.info("E1a: default-chain submitblock rejects a high-hash block")
        # ntime offsets keep headers distinct if a case unexpectedly accepted.
        block = make_successor(prev["hash_int"], prev["height"], prev["ntime"], nbits=DIFF1_NBITS, mine=False)
        result = node.submitblock(block.serialize().hex())
        assert_reject_reason(result, "high-hash", context="E1a")
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 0)

        self.log.info("E1b: default-chain submitblock rejects claimed-nBits ≠ DAA (hash valid)")
        block = make_successor(prev["hash_int"], prev["height"], prev["ntime"] + 1, nbits=DIFF1_NBITS, mine=True)
        result = node.submitblock(block.serialize().hex())
        assert_reject_reason(result, "bad-diffbits", context="E1b")
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 0)

        self.log.info("E3-hash: default-chain P2P still rejects high-hash")
        self._p2p_reject(
            node,
            make_successor(prev["hash_int"], prev["height"], prev["ntime"] + 2, nbits=DIFF1_NBITS, mine=False),
            expected_log="high-hash",
            expect_disconnect=True,
            tip=tip,
        )

        self.log.info("E3-nBits: default-chain P2P still rejects bad-diffbits")
        self._p2p_reject(
            node,
            make_successor(prev["hash_int"], prev["height"], prev["ntime"] + 3, nbits=DIFF1_NBITS, mine=True),
            expected_log="bad-diffbits",
            expect_disconnect=False,
            tip=tip,
        )

    def _p2p_reject(self, node, block, *, expected_log, expect_disconnect, tip):
        peer = node.add_p2p_connection(P2PInterface())
        # timeout>0: send_without_ping is async; wait for the log after yield.
        with node.assert_debug_log([expected_log], timeout=60):
            peer.send_without_ping(msg_block(block))
            if expect_disconnect:
                peer.wait_for_disconnect()
        assert_equal(node.getbestblockhash(), tip)
        assert_equal(node.getblockcount(), 0)
        node.disconnect_p2ps()


if __name__ == "__main__":
    SubmitBlockPoWGuardTest(__file__).main()
