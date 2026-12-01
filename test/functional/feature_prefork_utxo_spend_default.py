#!/usr/bin/env python3
# Copyright (c) 2026 BMB U0 tests. When copied into bitcoin--bmb, replace this
# header with the tree's usual license notice.
"""§11 default: pre-fork UTXOs are not blocked after height 556760.

Apply as: test/functional/feature_prefork_utxo_spend_default.py

"포크 이전 UTXO" = an output created at height <= 556759 that was unspent at
the fork (556759). The default (and this change) is not to add a rule that
rejects spending it at height >= 556760.

This test does not invent a freeze flag or a reject reason. It spends such a
UTXO after the fork and expects no prefork-freeze rejection.

A full 556760-block mine is not practical in the functional framework. The
test runs only when a gncnet datadir / fixture already at height >= 556760,
with a spendable pre-fork coin, is provided:

  BMB_GNC_PREFORK_DATADIR  — path to a node datadir
  BMB_GNC_PREFORK_TXID     — txid of a pre-fork (nHeight <= 556759) output
  BMB_GNC_PREFORK_VOUT     — vout index
  BMB_GNC_PREFORK_PRIVKEY  — optional WIF to import for signing

Without those, the test is skipped (not failed, and not marked as a pass of
§11). 그로기: 레거시 재구성 픽스처가 준비되면 이 환경변수로 실행을 요청할 것.
"""

import os

from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal


class PreforkUtxoSpendDefaultTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.chain = "gncnet"

    def skip_test_if_missing_module(self):
        # Called from setup() after logging, before setup_chain/setup_network.
        # Raise the framework SkipTest (not unittest.SkipTest) so main() sets
        # TestStatus.SKIPPED and exits 77. Missing fixture must not look like a pass.
        needed = ["BMB_GNC_PREFORK_DATADIR", "BMB_GNC_PREFORK_TXID", "BMB_GNC_PREFORK_VOUT"]
        missing = [k for k in needed if not os.environ.get(k)]
        if missing:
            raise SkipTest(
                "§11 runtime spend requires env %s; skip is neither a pass nor a fail of the default-allow rule"
                % ",".join(missing)
            )

    def add_options(self, parser):
        # Keep CLI open for a later runner wrapper; env vars are the documented hook.
        pass

    def run_test(self):
        # Fixture presence was required in skip_test_if_missing_module.
        node = self.nodes[0]
        info = node.getblockchaininfo()
        assert_equal(info["chain"], "gncnet")
        assert info['blocks'] >= 556760, info

        txid = os.environ["BMB_GNC_PREFORK_TXID"]
        vout = int(os.environ["BMB_GNC_PREFORK_VOUT"])
        priv = os.environ.get("BMB_GNC_PREFORK_PRIVKEY")
        if priv:
            try:
                node.importprivkey(priv, "", False)
            except Exception as exc:
                self.log.warning("importprivkey failed: %s", exc)

        utxos = node.listunspent(0, 99999999)
        match = [u for u in utxos if u.get("txid") == txid and u.get("vout") == vout]
        assert match, "pre-fork UTXO %s:%s is not spendable in the wallet" % (txid, vout)

        addr = node.getnewaddress()
        raw = node.createrawtransaction([{"txid": txid, "vout": vout}], {addr: match[0]["amount"]})
        # Fee: subtract a small amount from the output if the helper exists.
        try:
            raw = node.fundrawtransaction(raw)["hex"]
        except Exception:
            pass
        signed = node.signrawtransactionwithwallet(raw)
        assert signed.get("complete"), signed
        # Default rule: this spend is allowed. A prefork-freeze reject must fail the test.
        txid_new = node.sendrawtransaction(signed["hex"])
        assert txid_new


if __name__ == "__main__":
    PreforkUtxoSpendDefaultTest(__file__).main()
