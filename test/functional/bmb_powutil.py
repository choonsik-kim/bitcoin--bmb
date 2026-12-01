#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""Helpers for C/E functional tests (not a test_runner script).

Difficulty-1 compact nBits (0x1d00ffff) is mineable in Python. Do not use
unmined high-difficulty headers (e.g. 0x1A01A53D) to satisfy a pass case.
Never call getblock/getblockheader/getdifficulty: those RPCs derive a target
from nBits and can abort when nBits is outside pow_limit.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import uint256_from_compact

# Bitcoin difficulty 1 / typical genesis nBits and gncnet·bmbnet height-1 required bits (§15.3).
DIFF1_NBITS = 0x1D00FFFF


def ensure_high_hash(block):
    """Increment nNonce until hash_int is strictly above the claimed nBits target."""
    target = uint256_from_compact(block.nBits)
    start = block.nNonce
    while block.hash_int <= target:
        block.nNonce = (block.nNonce + 1) & 0xFFFFFFFF
        if block.nNonce == start:
            raise AssertionError(
                "could not find a high-hash nonce for nBits=0x%08x" % (block.nBits,)
            )
    return block


def genesis_prev(node):
    """Prev hash/time/height for a height-1 block without nBits→target RPCs.

    Time is getblockchaininfo()['mediantime'] while the tip is still genesis
    (with only genesis, MTP is the genesis timestamp). Hash/height come from
    getbestblockhash and getblockcount.
    """
    info = node.getblockchaininfo()
    return {
        "chain": info["chain"],
        "hash_hex": node.getbestblockhash(),
        "hash_int": int(node.getbestblockhash(), 16),
        "height": node.getblockcount() + 1,
        "ntime": info["mediantime"] + 1,
        "count": node.getblockcount(),
        "mediantime": info["mediantime"],
    }


def make_successor(hashprev, height, ntime, *, nbits, mine, coinbase=None):
    """create_block then set nBits. Mine to that claimed target, or force high-hash."""
    if coinbase is None:
        coinbase = create_coinbase(height)
    # ntime is keyword-only. create_block defaults to REGTEST_N_BITS (0x207fffff);
    # callers that need difficulty 1 must pass nbits=DIFF1_NBITS.
    block = create_block(hashprev, coinbase, ntime=ntime)
    block.nBits = nbits
    if mine:
        block.solve()
    else:
        ensure_high_hash(block)
    return block


def set_coinbase_value(coinbase, value_sat):
    for txout in coinbase.vout:
        txout.nValue = 0
    coinbase.vout[-1].nValue = value_sat
    # CTransaction has no rehash(); txid is a serialize-backed property.
    return coinbase


def assert_reject_reason(result, needle, *, context):
    """submitblock must reject. If the RPC returns a string, it must name needle."""
    assert result is not None, "%s: submitblock accepted a block that must be rejected, result=%r" % (
        context,
        result,
    )
    if isinstance(result, str):
        assert needle in result, "%s: expected %r in reject reason, got %r" % (context, needle, result)
