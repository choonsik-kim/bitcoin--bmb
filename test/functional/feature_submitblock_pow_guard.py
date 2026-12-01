#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""submitblock / P2P PoW isolation (acceptance E1, E3).

Apply as: test/functional/feature_submitblock_pow_guard.py

E1: default-chain (regtest) submitblock of a block with wrong nBits/PoW is
    rejected (check_pow=true). Current feat still passes check_pow=false on
    every chain, so this test is expected to FAIL until U5.
E3: P2P delivery on a default chain still checks PoW (regression; not changed
    by this work). Expected to PASS on current feat per spec §2
    (P2P net_processing uses ProcessNewBlock default check_pow=true).

E2 (gncnet submitblock skip) is in feature_submitblock_pow_guard_gncnet.py.
Do not use explorer fields. Exact reject-reason strings are not in the spec;
rejection is asserted by a non-success submitblock result and an unchanged tip.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import msg_block
from test_framework.p2p import P2PInterface
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal


def make_bad_pow_block(node):
    """Build a successor of the tip whose nBits/PoW is wrong.

    E1 wording: '헤더 nBits/PoW가 잘못된 블록'.
    On regtest the default target is very easy, so an unsolved header may still
    meet the real target. The header nBits is set to a hard target the hash
    will not meet, which is also not the required difficulty.
    """
    tip_hash = node.getbestblockhash()
    tip = node.getblock(tip_hash)
    height = tip["height"] + 1
    # create_block(hashprev, coinbase, *, ntime=...): ntime is keyword-only.
    # CBlock has no rehash(); hash_int/hash_hex are computed from the header.
    block = create_block(int(tip_hash, 16), create_coinbase(height), ntime=tip["time"] + 1)
    # 0x1a01a53d is a hard target (BMB ASERT anchor bits). Do not solve.
    block.nBits = 0x1A01A53D
    return block


class SubmitBlockPoWGuardTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def run_test(self):
        node = self.nodes[0]
        self.generate(node, 1)

        self.log.info("E1: default-chain submitblock rejects a bad-nBits/PoW block")
        self._test_e1_submitblock_rejects(node)

        self.log.info("E3: default-chain P2P delivery still checks PoW")
        self._test_e3_p2p_rejects(node)

    def _test_e1_submitblock_rejects(self, node):
        tip = node.getbestblockhash()
        block = make_bad_pow_block(node)
        result = node.submitblock(block.serialize().hex())
        # submitblock returns None on acceptance, a string (or equivalent) on reject.
        assert result is not None, 'submitblock accepted a block that must be rejected, result=%r' % (result,)
        assert_equal(node.getbestblockhash(), tip)

    def _test_e3_p2p_rejects(self, node):
        tip = node.getbestblockhash()
        peer = node.add_p2p_connection(P2PInterface())
        block = make_bad_pow_block(node)
        # A bad-PoW block is rejected (high-hash) and the node disconnects
        # the misbehaving peer. send_and_ping cannot be used: it requires
        # the connection to stay up. send_without_ping + wait_for_disconnect
        # is the framework pattern when a message leads to a disconnect.
        with node.assert_debug_log(["high-hash"]):
            peer.send_without_ping(msg_block(block))
            peer.wait_for_disconnect()
        assert_equal(node.getbestblockhash(), tip)
        node.disconnect_p2ps()


if __name__ == "__main__":
    SubmitBlockPoWGuardTest(__file__).main()
