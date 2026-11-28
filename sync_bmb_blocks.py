#!/usr/bin/env python3
"""BMB Esplora API(blockchain.mobick.info)에서 블록을 가져와 bmbnet 노드에 submitblock으로 주입하는 스크립트.

성능 개선:
- aiohttp.ClientSession 재사용으로 TCP/TLS 핸드셰이크 오버헤드 감소
- asyncio.Semaphore로 블록 hex 조회 동시성 제어 (기본 5)
- SQLite 캐싱으로 재실행 시 API 호출 최소화
- submitblock은 체인 순서 보장을 위해 순차 실행

시작 높이 결정 우선순위 (--start-height 미지정 시):
  1. 로컬 노드 getblockcount 결과 + 1
  2. 캐시 DB(sync_bmb_blocks_cache.sqlite) 최대 height + 1
  3. 둘 다 실패하면 1부터

사용 예:
  python sync_bmb_blocks.py --bitcoin-cli .\\build\\bin\\Debug\\bitcoin-cli.exe --concurrency 5
  python sync_bmb_blocks.py --bitcoin-cli .\\build\\bin\\Debug\\bitcoin-cli.exe --start-height 68278
"""

import argparse
import asyncio
import sqlite3
import subprocess
import sys
import time

import aiohttp

DEFAULT_API_BASE = "https://blockchain.mobick.info"
DEFAULT_CHAIN = "bmbnet"
DEFAULT_BITCOIN_CLI = "bitcoin-cli"
DEFAULT_TIMEOUT = 30
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 2.0
DEFAULT_CONCURRENCY = 5
DEFAULT_CACHE_DB = "sync_bmb_blocks_cache.sqlite"


def log(msg):
    print(msg, flush=True)


class BlockCache:
    """블록 hex를 SQLite에 캐싱한다. (height, block_hash) -> hex"""

    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS blocks ("
            "  height INTEGER PRIMARY KEY,"
            "  block_hash TEXT NOT NULL,"
            "  hex TEXT NOT NULL"
            ")"
        )
        self.conn.commit()

    def get(self, height):
        row = self.conn.execute(
            "SELECT block_hash, hex FROM blocks WHERE height = ?", (height,)
        ).fetchone()
        if row is None:
            return None
        return row[0], row[1]

    def put(self, height, block_hash, block_hex):
        self.conn.execute(
            "INSERT OR REPLACE INTO blocks (height, block_hash, hex) VALUES (?, ?, ?)",
            (height, block_hash, block_hex),
        )
        self.conn.commit()

    def max_height(self):
        """캐시에 저장된 가장 높은 블록 높이를 반환. 없으면 None."""
        row = self.conn.execute("SELECT MAX(height) FROM blocks").fetchone()
        if row is None or row[0] is None:
            return None
        return int(row[0])

    def close(self):
        self.conn.close()


async def http_get_text(session, url, timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                resp.raise_for_status()
                return (await resp.text()).strip()
        except Exception as e:
            last_err = e
            if attempt < retries:
                log(f"  [경고] GET 실패 ({attempt}/{retries}): {url} -> {e}")
                await asyncio.sleep(DEFAULT_RETRY_DELAY * attempt)
            else:
                raise RuntimeError(f"GET 실패: {url} -> {e}") from e
    raise RuntimeError(f"GET 실패: {url} -> {last_err}")


async def http_get_bytes(session, url, timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                resp.raise_for_status()
                return await resp.read()
        except Exception as e:
            last_err = e
            if attempt < retries:
                log(f"  [경고] GET 실패 ({attempt}/{retries}): {url} -> {e}")
                await asyncio.sleep(DEFAULT_RETRY_DELAY * attempt)
            else:
                raise RuntimeError(f"GET 실패: {url} -> {e}") from e
    raise RuntimeError(f"GET 실패: {url} -> {last_err}")


async def get_tip_height(session, api_base):
    text = await http_get_text(session, f"{api_base}/api/blocks/tip/height")
    return int(text)


async def get_block_hash(session, api_base, height):
    """Esplora: /api/block-height/{height}는 블록 해시를 반환"""
    return await http_get_text(session, f"{api_base}/api/block-height/{height}")


async def get_block_hex(session, api_base, block_hash):
    """Esplora: /api/block/{hash}/raw에서 원시 블록 바이너리 데이터를 얻은 후 hex로 변환"""
    url = f"{api_base}/api/block/{block_hash}/raw"
    raw_bytes = await http_get_bytes(session, url)
    return raw_bytes.hex()


def submit_block(bitcoin_cli, chain, block_hex, timeout=DEFAULT_TIMEOUT):
    # -stdin을 사용하여 stdin에서 hexdata 매개변수를 읽도록 지시
    cmd = [bitcoin_cli, f"-{chain}", "-stdin", "submitblock"]
    try:
        proc = subprocess.run(
            cmd,
            input=block_hex,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("submitblock 타임아웃") from e

    if proc.returncode != 0:
        raise RuntimeError(f"bitcoin-cli 오류: {proc.stderr or proc.stdout}")
    return (proc.stdout or "").strip()


def get_local_tip_height(bitcoin_cli, chain, timeout=DEFAULT_TIMEOUT):
    """로컬 노드의 현재 블록 높이를 조회한다. (getblockcount)"""
    cmd = [bitcoin_cli, f"-{chain}", "getblockcount"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("getblockcount 타임아웃") from e

    if proc.returncode != 0:
        raise RuntimeError(f"bitcoin-cli 오류: {proc.stderr or proc.stdout}")
    return int((proc.stdout or "").strip())


async def fetch_block(session, api_base, height, semaphore, cache):
    """캐시 우선 조회. 없으면 API에서 가져와 캐시에 저장."""
    cached = cache.get(height)
    if cached is not None:
        return cached

    async with semaphore:
        block_hash = await get_block_hash(session, api_base, height)
        block_hex = await get_block_hex(session, api_base, block_hash)
    cache.put(height, block_hash, block_hex)
    return block_hash, block_hex


async def run(args):
    log(f"[정보] API: {args.api_base}")
    log(f"[정보] bitcoin-cli: {args.bitcoin_cli} -{args.chain}")
    log(f"[정보] 동시성: {args.concurrency}, 캐시 DB: {args.cache_db}")

    cache = BlockCache(args.cache_db)
    semaphore = asyncio.Semaphore(args.concurrency)

    connector = aiohttp.TCPConnector(limit=args.concurrency * 2)
    async with aiohttp.ClientSession(
        connector=connector,
        headers={"User-Agent": "sync_bmb_blocks/2.0"},
    ) as session:
        try:
            tip = await get_tip_height(session, args.api_base)
        except Exception as e:
            log(f"[오류] tip height 조회 실패: {e}")
            cache.close()
            return 1

        # 시작 높이 결정
        if args.start_height is not None:
            start = max(1, args.start_height)
            log(f"[정보] 수동 지정 시작 높이: {start}")
        else:
            start = None

            # 1순위: 로컬 노드 현재 높이
            try:
                local_tip = get_local_tip_height(args.bitcoin_cli, args.chain)
                start = local_tip + 1
                log(f"[정보] 로컬 노드 높이: {local_tip} → 시작 높이: {start}")
            except Exception as e:
                log(f"[경고] 로컬 노드 높이 조회 실패: {e}")

            # 2순위: 캐시 DB 최대 높이
            if start is None:
                cache_max = cache.max_height()
                if cache_max is not None:
                    start = cache_max + 1
                    log(f"[정보] 캐시 DB 최대 높이: {cache_max} → 시작 높이: {start}")
                else:
                    start = 1
                    log("[정보] 캐시 없음 → 시작 높이: 1")

        end = tip if args.end_height is None else min(args.end_height, tip)

        log(f"[정보] API tip height: {tip}")
        log(f"[정보] 처리 범위: {start} ~ {end} (총 {max(0, end - start + 1)}개)")

        if start > end:
            log("[정보] 처리할 블록 없음 (이미 최신 상태)")
            cache.close()
            return 0

        submitted = skipped = failed = 0
        heights = list(range(start, end + 1))

        # 블록 hex를 병렬로 미리 가져온다 (순서 유지).
        tasks = [
            asyncio.create_task(fetch_block(session, args.api_base, h, semaphore, cache))
            for h in heights
        ]

        try:
            for height, task in zip(heights, tasks):
                prefix = f"[{height}/{end}]"
                try:
                    block_hash, block_hex = await task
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
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    failed += 1
                    log(f"{prefix} ERROR: {e}")
                    if args.stop_on_error:
                        break
        finally:
            # 남아있는 task를 취소하고 정리하여 "Task was destroyed but it is pending!" 방지
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    cache.close()
    log(f"\n[완료] 제출 성공: {submitted}, 중복: {skipped}, 실패: {failed}")
    return 0 if failed == 0 else 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-base", default=DEFAULT_API_BASE)
    parser.add_argument("--chain", default=DEFAULT_CHAIN)
    parser.add_argument("--bitcoin-cli", default=DEFAULT_BITCOIN_CLI)
    parser.add_argument(
        "--start-height",
        type=int,
        default=None,
        help="시작 높이 (미지정 시: 로컬 노드 높이 → 캐시 DB 최대 높이 순으로 자동 결정)",
    )
    parser.add_argument("--end-height", type=int, default=None)
    parser.add_argument("--stop-on-error", action="store_true")
    parser.add_argument(
        "--concurrency",
        type=int,
        default=DEFAULT_CONCURRENCY,
        help=f"동시 API 요청 수 (기본: {DEFAULT_CONCURRENCY})",
    )
    parser.add_argument(
        "--cache-db",
        default=DEFAULT_CACHE_DB,
        help=f"SQLite 캐시 파일 경로 (기본: {DEFAULT_CACHE_DB})",
    )
    args = parser.parse_args()

    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        log("\n[정보] 사용자 중단")
        return 130


if __name__ == "__main__":
    sys.exit(main())