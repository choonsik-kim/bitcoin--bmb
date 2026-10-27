#!/usr/bin/env python3
"""BMB Esplora API(blockchain.mobick.info)에서 블록을 가져와 bmbnet 노드에 submitblock으로 주입하는 스크립트."""

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

DEFAULT_API_BASE = "https://blockchain.mobick.info"
DEFAULT_CHAIN = "bmbnet"
DEFAULT_BITCOIN_CLI = "bitcoin-cli"
DEFAULT_TIMEOUT = 30
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 2.0

def log(msg):
    print(msg, flush=True)

def http_get_json(url, timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sync_bmb_blocks/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            if attempt < retries:
                log(f"  [경고] GET 실패 ({attempt}/{retries}): {url} -> {e}")
                time.sleep(DEFAULT_RETRY_DELAY * attempt)
            else:
                raise RuntimeError(f"GET 실패: {url} -> {e}") from e
    raise RuntimeError(f"GET 실패: {url} -> {last_err}")

def http_get_text(url, timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sync_bmb_blocks/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8").strip()
        except Exception as e:
            last_err = e
            if attempt < retries:
                log(f"  [경고] GET 실패 ({attempt}/{retries}): {url} -> {e}")
                time.sleep(DEFAULT_RETRY_DELAY * attempt)
            else:
                raise RuntimeError(f"GET 실패: {url} -> {e}") from e
    raise RuntimeError(f"GET 실패: {url} -> {last_err}")

def get_tip_height(api_base):
    text = http_get_text(f"{api_base}/api/blocks/tip/height")
    return int(text)

def get_block_hash(api_base, height):
    """Esplora: /api/block-height/{height}는 블록 해시를 반환"""
    return http_get_text(f"{api_base}/api/block-height/{height}")

def get_block_hex(api_base, block_hash):
    """Esplora: /api/block/{hash}/raw에서 원시 블록 바이너리 데이터를 얻은 후 hex로 변환"""
    url = f"{api_base}/api/block/{block_hash}/raw"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "sync_bmb_blocks/1.0"})
        with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
            raw_bytes = resp.read()
        return raw_bytes.hex()
    except Exception as e:
        raise RuntimeError(f"블록 원시 데이터를 가져올 수 없음: {block_hash} -> {e}")

def submit_block(bitcoin_cli, chain, block_hex, timeout=DEFAULT_TIMEOUT):
    cmd = [bitcoin_cli, f"-{chain}", "submitblock", block_hex]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"bitcoin-cli 오류: {proc.stderr or proc.stdout}")
    return (proc.stdout or "").strip()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-base", default=DEFAULT_API_BASE)
    parser.add_argument("--chain", default=DEFAULT_CHAIN)
    parser.add_argument("--bitcoin-cli", default=DEFAULT_BITCOIN_CLI)
    parser.add_argument("--start-height", type=int, default=1)
    parser.add_argument("--end-height", type=int, default=None)
    parser.add_argument("--stop-on-error", action="store_true")
    args = parser.parse_args()

    log(f"[정보] API: {args.api_base}")
    log(f"[정보] bitcoin-cli: {args.bitcoin_cli} -{args.chain}")

    tip = get_tip_height(args.api_base)
    start = max(1, args.start_height)
    end = tip if args.end_height is None else min(args.end_height, tip)

    log(f"[정보] tip height: {tip}")
    log(f"[정보] 처리 범위: {start} ~ {end} (총 {end - start + 1}개)")

    submitted = skipped = failed = 0
    for height in range(start, end + 1):
        prefix = f"[{height}/{end}]"
        try:
            block_hash = get_block_hash(args.api_base, height)
            block_hex = get_block_hex(args.api_base, block_hash)
            result = submit_block(args.bitcoin_cli, args.chain, block_hex)
            if result == "":
                submitted += 1
                log(f"{prefix} OK  {block_hash[:16]}...")
            elif result == "duplicate":
                skipped += 1
                log(f"{prefix} SKIP (duplicate) {block_hash[:16]}...")
            else:
                failed += 1
                log(f"{prefix} FAIL ({result}) {block_hash[:16]}...")
                if args.stop_on_error:
                    break
        except Exception as e:
            failed += 1
            log(f"{prefix} ERROR: {e}")
            if args.stop_on_error:
                break

    log(f"\n[완료] 제출 성공: {submitted}, 중복: {skipped}, 실패: {failed}")
    return 0 if failed == 0 else 2

if __name__ == "__main__":
    sys.exit(main())
