#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""Print deterministic C1/C3/C4 header prefixes for offline nonce search.

Not a test script. Add to test_runner.py NON_SCRIPTS, not BASE_SCRIPTS.
Runs without a bitcoind. Does not hardcode gncnet/bmbnet genesis hash or time:
pass them on the command line (read from a node with getbestblockhash /
getblockchaininfo mediantime while the tip is still genesis).

Usage (from the functional test directory, with test_framework on PYTHONPATH):

  python3 bmb_print_nonce_targets.py --genesis-hash <64-hex> --genesis-time <unix>
  python3 bmb_print_nonce_targets.py --genesis-hash <64-hex> --genesis-time <unix> \\
      --c1-nonce <int-or-0xhex>

C4's hashPrevBlock is the C1 block hash, so C4 is only complete when --c1-nonce
is given. Without it, the C4 object has status "needs_c1_nonce" and no prefix.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running from this folder inside the bitcoin tree, or with PYTHONPATH
# pointing at <bitcoin>/test/functional (this box: repo-snap copy).
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

try:
    from test_framework.blocktools import VERSIONBITS_LAST_OLD_BLOCK_VERSION
    from test_framework.messages import MAX_SEQUENCE_NONFINAL
except ImportError:
    sys.stderr.write(
        "test_framework not found. Run with PYTHONPATH set to "
        "<bitcoin-tree>/test/functional (directory that contains test_framework/).\n"
    )
    raise SystemExit(2)

from bmb_powutil import (
    C1_SAT,
    CASE_NTIME_OFFSET,
    C_OVERSIZE_SAT,
    DIFF1_NBITS,
    build_cb_block,
    case_ntime,
    header_80_nonce0_hex,
    header_prefix_76_hex,
)


def _parse_hash(text: str) -> tuple[str, int]:
    h = text.strip().lower()
    if h.startswith("0x"):
        h = h[2:]
    if len(h) != 64 or any(c not in "0123456789abcdef" for c in h):
        raise argparse.ArgumentTypeError("genesis hash must be 32-byte hex (64 chars), not a hardcoded chain constant")
    return h, int(h, 16)


def _parse_nonce(text: str) -> int:
    t = text.strip().lower()
    val = int(t, 16) if t.startswith("0x") else int(t, 10)
    if val < 0 or val > 0xFFFFFFFF:
        raise argparse.ArgumentTypeError("nonce must fit in uint32")
    return val


def _coinbase_info(block) -> dict:
    tx = block.vtx[0]
    assert len(tx.vin) == 1
    assert len(tx.vout) == 1
    wit_null = (not hasattr(tx, "wit")) or tx.wit.is_null()
    return {
        "version": tx.version,
        "nLockTime": tx.nLockTime,
        "vin0_prevout": "null (0:ffffffff)",
        "bip34_scriptSig_hex": bytes(tx.vin[0].scriptSig).hex(),
        "nSequence": tx.vin[0].nSequence,
        "nSequence_name": "MAX_SEQUENCE_NONFINAL",
        "nSequence_value": MAX_SEQUENCE_NONFINAL,
        "nValue": tx.vout[0].nValue,
        "scriptPubKey_hex": bytes(tx.vout[0].scriptPubKey).hex(),
        "scriptPubKey": "OP_TRUE",
        "witness": not wit_null,
        "txid_hex": tx.txid_hex if hasattr(tx, "txid_hex") else None,
    }


def _case_obj(name, *, chain, height, hashprev_hex, hashprev_int, genesis_time, value_sat, nonce=None):
    ntime = case_ntime(genesis_time, name)
    block = build_cb_block(
        hashprev=hashprev_int,
        height=height,
        ntime=ntime,
        nbits=DIFF1_NBITS,
        value_sat=value_sat,
    )
    if nonce is not None:
        block.nNonce = nonce
    out = {
        "case": name,
        "chain": chain,
        "height": height,
        "nBits": "0x%08x" % DIFF1_NBITS,
        "nVersion": block.nVersion,
        "nVersion_source": "create_block default VERSIONBITS_LAST_OLD_BLOCK_VERSION=%d" % VERSIONBITS_LAST_OLD_BLOCK_VERSION,
        "hashPrevBlock": hashprev_hex,
        "nTime": ntime,
        "nTime_rule": "genesis_mediantime + %d" % CASE_NTIME_OFFSET[name],
        "genesis_time_used": genesis_time,
        "hashMerkleRoot": "%064x" % block.hashMerkleRoot,
        "coinbase": _coinbase_info(block),
        "merkle": "single-tx block; hashMerkleRoot = coinbase txid (no witness in merkle)",
        "header_prefix_76_hex": header_prefix_76_hex(block),
        "header_80_nonce0_hex": header_80_nonce0_hex(block),
        "status": "ready_for_nonce_search",
    }
    if nonce is not None:
        out["nNonce_applied"] = nonce
        out["resulting_hash_hex"] = block.hash_hex
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--genesis-hash",
        help="64-char hex genesis block hash (RPC getbestblockhash while tip is genesis). Required; not hardcoded.",
    )
    parser.add_argument(
        "--genesis-time",
        type=int,
        help="Genesis timestamp (unix). Use getblockchaininfo mediantime while tip is genesis. Required; not hardcoded.",
    )
    parser.add_argument(
        "--chain",
        choices=("bmbnet", "gncnet", "all"),
        default="all",
        help="Which cases to emit. bmbnet=C1(+C4), gncnet=C3. 'all' uses the same "
             "genesis inputs for every case — only valid as a format demo; real "
             "nonce search must pass that chain's own genesis hash and time.",
    )
    parser.add_argument(
        "--c1-nonce",
        type=_parse_nonce,
        default=None,
        help="C1 nonce (uint32 or 0xhex). Required to emit a complete C4 target (C4.prev = C1 hash).",
    )
    args = parser.parse_args(argv)

    if not args.genesis_hash or args.genesis_time is None:
        sys.stderr.write(
            "입력이 필요합니다. 제네시스 해시/시각은 스펙이나 이 스크립트에 하드코딩하지 않습니다.\n"
            "노드에서 팁이 제네시스일 때:\n"
            "  getbestblockhash\n"
            "  getblockchaininfo 의 mediantime\n"
            "사용법:\n"
            "  PYTHONPATH=<bitcoin>/test/functional python3 bmb_print_nonce_targets.py \\\n"
            "    --genesis-hash <64-hex> --genesis-time <unix> [--c1-nonce <n>]\n"
        )
        return 2

    genesis_hex, genesis_int = _parse_hash(args.genesis_hash)
    genesis_time = args.genesis_time

    cases = []
    if args.chain in ("bmbnet", "all"):
        cases.append(
            _case_obj("C1", chain="bmbnet", height=1, hashprev_hex=genesis_hex, hashprev_int=genesis_int,
                      genesis_time=genesis_time, value_sat=C1_SAT, nonce=args.c1_nonce)
        )
        if args.c1_nonce is None:
            cases.append({
                "case": "C4",
                "chain": "bmbnet",
                "height": 2,
                "nBits": "0x%08x" % DIFF1_NBITS,
                "nTime_rule": "genesis_mediantime + %d (C1.nTime + 1)" % CASE_NTIME_OFFSET["C4"],
                "hashPrevBlock": None,
                "status": "needs_c1_nonce",
                "note": "C4.hashPrevBlock is the mined C1 hash. Re-run with --chain bmbnet --c1-nonce <n> after C1 is solved.",
            })
        else:
            c1 = next(c for c in cases if c["case"] == "C1")
            c1_hash_hex = c1["resulting_hash_hex"]
            cases.append(
                _case_obj(
                    "C4",
                    chain="bmbnet",
                    height=2,
                    hashprev_hex=c1_hash_hex,
                    hashprev_int=int(c1_hash_hex, 16),
                    genesis_time=genesis_time,
                    value_sat=C_OVERSIZE_SAT,
                )
            )
    if args.chain in ("gncnet", "all"):
        cases.append(
            _case_obj("C3", chain="gncnet", height=1, hashprev_hex=genesis_hex, hashprev_int=genesis_int,
                      genesis_time=genesis_time, value_sat=C_OVERSIZE_SAT)
        )

    warning = None
    if args.chain == "all":
        warning = (
            "chain=all reuses one genesis hash/time for bmbnet and gncnet. "
            "That is only for format demonstration. For a real nonce search, "
            "run once with --chain bmbnet and once with --chain gncnet, each "
            "with that chain's getbestblockhash and genesis mediantime."
        )

    doc = {
        "tool": "bmb_print_nonce_targets.py",
        "offline": True,
        "chain": args.chain,
        "nBits_all_cases": "0x%08x" % DIFF1_NBITS,
        "warning": warning,
        "note": "Inputs are caller-provided. Demo hashes are not chain genesis constants. "
                "Nonce search is out of band; this tool only prints the deterministic header.",
        "cases": cases,
    }
    json.dump(doc, sys.stdout, indent=2, sort_keys=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
