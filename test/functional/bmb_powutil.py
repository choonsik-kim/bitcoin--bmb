#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""Helpers for C/E functional tests (not a test_runner script).

Add this file to test_runner.py NON_SCRIPTS, not BASE_SCRIPTS.

Difficulty-1 compact nBits (0x1d00ffff, ~2^32 hashes) is not practical to
mine in Python (~4.1 hours at the measured 2.9e5 h/s). Do not call solve()
on that target. gncnet/bmbnet height-1/2 blocks use FIXED_NONCES instead.
Regtest cases that need a valid hash with nBits ≠ DAA use REGTEST_HARDER_NBITS
(0x1f00ffff, ~2^16 hashes, a few seconds) and may call solve().

Never call getblock/getblockheader/getdifficulty: those RPCs derive a target
from nBits and can abort when nBits is outside pow_limit.
"""

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import uint256_from_compact

# Bitcoin difficulty 1 / typical genesis nBits and gncnet·bmbnet height-1 required bits (§15.3).
DIFF1_NBITS = 0x1D00FFFF
# Harder than regtest required 0x207fffff, still inside typical regtest powLimit.
# ~2^16 hashes; practical for solve(). Not valid on chains whose powLimit is 0x1d00ffff.
REGTEST_HARDER_NBITS = 0x1F00FFFF

COIN = 100_000_000
# 19,687,503.125 BTC — C1 observed passing amount, not a newly fixed cap.
C1_SAT = 1_968_750_312_500_000
# Height-2 (bmbnet) / height-1 (gncnet, C2) oversize: 50 BTC + 1 sat.
C_OVERSIZE_SAT = 50 * COIN + 1

# nTime = genesis_mediantime + offset. Deterministic per chain genesis time.
# C4 is C1.nTime + 1, i.e. the same genesis mediantime + 2.
CASE_NTIME_OFFSET = {
    "C1": 1,
    "C3": 1,
    "C4": 2,
}

# Filled from bmb-lab nonce search (bmb_print_nonce_targets.py).
# None is not a skip: apply_fixed_nonce() fails with the header hex to solve.
FIXED_NONCES = {
    "C1": None,  # full uint32 space has no hash <= 0x1d00ffff for this header
    "C3": 574151431,
    "C4": None,  # C4.prev is C1 hash; C1 nonce does not exist
}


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
    getbestblockhash and getblockcount. Genesis hash/time are chain constants
    and are not hardcoded here.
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


def case_ntime(genesis_mediantime, case):
    return genesis_mediantime + CASE_NTIME_OFFSET[case]


def set_coinbase_value(coinbase, value_sat):
    for txout in coinbase.vout:
        txout.nValue = 0
    coinbase.vout[-1].nValue = value_sat
    # CTransaction has no rehash(); txid is a serialize-backed property.
    return coinbase


def make_successor(hashprev, height, ntime, *, nbits, mine, coinbase=None):
    """create_block then set nBits. Mine only when mine=True (easy nBits only)."""
    if coinbase is None:
        coinbase = create_coinbase(height)
    # ntime is keyword-only. create_block defaults to REGTEST_N_BITS (0x207fffff).
    block = create_block(hashprev, coinbase, ntime=ntime)
    block.nBits = nbits
    if mine:
        if nbits == DIFF1_NBITS:
            raise AssertionError(
                "solve() on 0x1d00ffff is not practical in this test (~2^32 hashes). "
                "Use apply_fixed_nonce() or a mineable nBits such as 0x1f00ffff."
            )
        block.solve()
    else:
        ensure_high_hash(block)
    return block


def build_cb_block(*, hashprev, height, ntime, nbits, value_sat):
    """Deterministic coinbase exemption block (no mining, nonce left at 0)."""
    coinbase = set_coinbase_value(create_coinbase(height), value_sat)
    block = create_block(hashprev, coinbase, ntime=ntime)
    block.nBits = nbits
    block.nNonce = 0
    return block


def header_prefix_76_hex(block):
    """76-byte header prefix (nVersion..nBits), little-endian, nonce omitted."""
    return block._serialize_header()[:76].hex()


def header_80_nonce0_hex(block):
    """80-byte header with nNonce forced to 0."""
    saved = block.nNonce
    block.nNonce = 0
    try:
        return block._serialize_header().hex()
    finally:
        block.nNonce = saved


def apply_fixed_nonce(block, case):
    """Set a precomputed nonce. Never falls back to solve(). Fail, do not skip."""
    if case not in FIXED_NONCES:
        raise AssertionError("unknown fixed-nonce case %r" % (case,))
    nonce = FIXED_NONCES[case]
    prefix76 = header_prefix_76_hex(block)
    hdr80 = header_80_nonce0_hex(block)
    if nonce is None:
        raise AssertionError(
            "고정 nonce가 아직 없음 (case=%s). 이것은 실패이며 SkipTest/통과가 아니다. "
            "bmb-lab에서 bmb_print_nonce_targets.py가 출력한 헤더를 tools로 풀어 "
            "test/functional/bmb_powutil.py 의 FIXED_NONCES[%r] 에 정수 nonce를 넣을 것. "
            "header_prefix_76_hex=%s header_80_nonce0_hex=%s"
            % (case, case, prefix76, hdr80)
        )
    block.nNonce = int(nonce)
    target = uint256_from_compact(block.nBits)
    if block.hash_int > target:
        raise AssertionError(
            "고정 nonce가 헤더와 불일치: bmb-lab에서 tools로 다시 구하라 "
            "(case=%s, nNonce=%s, hash=%s, nBits=0x%08x, "
            "header_prefix_76_hex=%s, header_80_nonce0_hex=%s)"
            % (case, nonce, block.hash_hex, block.nBits, prefix76, hdr80)
        )
    return block


def assert_reject_reason(result, needle, *, context):
    """submitblock must reject. If the RPC returns a string, it must name needle."""
    assert result is not None, "%s: submitblock accepted a block that must be rejected, result=%r" % (
        context,
        result,
    )
    if isinstance(result, str):
        assert needle in result, "%s: expected %r in reject reason, got %r" % (context, needle, result)
