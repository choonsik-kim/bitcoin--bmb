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
import hashlib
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
DEFAULT_MAX_REORG_DEPTH = 50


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

    def delete(self, height):
        """해당 높이의 캐시 항목을 삭제한다. 삭제된 행 수를 반환."""
        cur = self.conn.execute("DELETE FROM blocks WHERE height = ?", (height,))
        self.conn.commit()
        return cur.rowcount

    def delete_above(self, height):
        """height보다 높은 캐시 항목을 모두 삭제한다. 삭제된 행 수를 반환."""
        cur = self.conn.execute("DELETE FROM blocks WHERE height > ?", (height,))
        self.conn.commit()
        return cur.rowcount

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


# bitcoin-cli 전역 옵션 (--datadir/--rpcport/--conf). main()에서 한 번 설정한다.
# 지정하지 않으면 빈 목록이라 기존 동작과 동일하다.
CLI_GLOBAL_OPTS = []


def build_cli_global_opts(datadir=None, rpcport=None, conf=None):
    opts = []
    if datadir:
        opts.append(f"-datadir={datadir}")
    if conf:
        opts.append(f"-conf={conf}")
    if rpcport is not None:
        opts.append(f"-rpcport={rpcport}")
    return opts


def submit_block(bitcoin_cli, chain, block_hex, timeout=DEFAULT_TIMEOUT):
    # -stdin을 사용하여 stdin에서 hexdata 매개변수를 읽도록 지시
    cmd = [bitcoin_cli, f"-{chain}"] + CLI_GLOBAL_OPTS + ["-stdin", "submitblock"]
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
    cmd = [bitcoin_cli, f"-{chain}"] + CLI_GLOBAL_OPTS + ["getblockcount"]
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


def run_bitcoin_cli(bitcoin_cli, chain, args, timeout=DEFAULT_TIMEOUT):
    """bitcoin-cli 명령을 실행하고 stdout(strip)을 반환한다."""
    cmd = [bitcoin_cli, f"-{chain}"] + CLI_GLOBAL_OPTS + list(args)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"{args[0]} 타임아웃") from e
    if proc.returncode != 0:
        raise RuntimeError(f"bitcoin-cli 오류: {proc.stderr or proc.stdout}")
    return (proc.stdout or "").strip()


def get_local_block_hash(bitcoin_cli, chain, height):
    return run_bitcoin_cli(bitcoin_cli, chain, ["getblockhash", str(height)])


def is_block_hash(text):
    return isinstance(text, str) and len(text) == 64 and all(c in "0123456789abcdefABCDEF" for c in text)


async def check_and_recover_reorg(session, args, cache, local_tip):
    """로컬 tip 해시와 익스플로러 해시를 비교해, 다르면 공통 조상까지 되돌린다.

    반환값: (상태, 복구 후 로컬 높이)
      상태: "ok"(일치/검사 생략), "recovered"(복구 완료), "abort"(안전하게 중단해야 함)
    재구성이 없으면 아무 출력도 하지 않는다.
    """
    cli, chain, api_base = args.bitcoin_cli, args.chain, args.api_base
    max_depth = args.max_reorg_depth

    try:
        local_tip_hash = get_local_block_hash(cli, chain, local_tip)
        api_tip_hash = await get_block_hash(session, api_base, local_tip)
    except Exception as e:
        log(f"[오류] 재구성 검사 실패 (tip 해시 조회 실패): {e} → 체인 변경 없이 중단합니다.")
        return "abort", local_tip

    if not is_block_hash(api_tip_hash):
        log(f"[오류] 재구성 검사 실패 (익스플로러 응답이 블록 해시가 아님): {api_tip_hash[:80]!r} → 체인 변경 없이 중단합니다.")
        return "abort", local_tip
    if not is_block_hash(local_tip_hash):
        log(f"[오류] 재구성 검사 실패 (로컬 응답이 블록 해시가 아님): {local_tip_hash[:80]!r} → 체인 변경 없이 중단합니다.")
        return "abort", local_tip

    if local_tip_hash.lower() == api_tip_hash.lower():
        return "ok", local_tip

    diverged_local = local_tip_hash
    diverged_api = api_tip_hash

    # 공통 조상 탐색 (최대 max_depth 블록 뒤로)
    ancestor = None
    lowest = max(0, local_tip - max_depth)
    for h in range(local_tip - 1, lowest - 1, -1):
        try:
            lh = get_local_block_hash(cli, chain, h)
            ah = await get_block_hash(session, api_base, h)
        except Exception as e:
            log(f"[오류] 재구성 복구 중단: 높이 {h} 해시 조회 실패: {e} (체인 변경 없음)")
            return "abort", local_tip
        if not is_block_hash(ah):
            log(f"[오류] 재구성 복구 중단: 높이 {h} 익스플로러 응답이 블록 해시가 아님: {ah[:80]!r} (체인 변경 없음)")
            return "abort", local_tip
        if lh.lower() == ah.lower():
            ancestor = h
            break

    if ancestor is None:
        log(
            f"[오류] 재구성 감지: 로컬 tip {local_tip} 해시가 익스플로러와 다르지만, "
            f"--max-reorg-depth={max_depth} 범위 안에서 공통 조상을 찾지 못했습니다. "
            f"익스플로러 이상일 수 있어 체인을 변경하지 않고 중단합니다."
        )
        log(f"       로컬 고아 후보: {diverged_local}")
        log(f"       익스플로러 해시: {diverged_api}")
        return "abort", local_tip

    try:
        orphan_hash = get_local_block_hash(cli, chain, ancestor + 1)
    except Exception as e:
        log(f"[오류] 재구성 복구 중단: 높이 {ancestor + 1} 로컬 해시 조회 실패: {e}")
        return "abort", local_tip

    log("[경고] ===== 체인 재구성(고아 블록) 감지 =====")
    log(f"[경고] 분기 높이: {ancestor + 1} (로컬 tip {local_tip})")
    log(f"[경고] 로컬 고아 블록 해시: {orphan_hash}")
    if ancestor + 1 == local_tip:
        log(f"[경고] 익스플로러 정식 블록 해시: {diverged_api}")
    else:
        log(f"[경고] 로컬 tip {local_tip} 해시: {diverged_local} / 익스플로러: {diverged_api}")
    log(f"[경고] 공통 조상 높이: {ancestor}")

    try:
        run_bitcoin_cli(cli, chain, ["invalidateblock", orphan_hash], timeout=max(DEFAULT_TIMEOUT, 300))
        new_tip = get_local_tip_height(cli, chain)
    except Exception as e:
        log(f"[오류] 재구성 복구 실패: invalidateblock 오류: {e}")
        return "abort", local_tip

    if new_tip != ancestor:
        log(f"[오류] 재구성 복구 실패: 무효화 후 로컬 높이 {new_tip} != 공통 조상 {ancestor}. 중단합니다.")
        return "abort", new_tip

    removed = cache.delete_above(ancestor)
    log(f"[경고] 고아 블록 {orphan_hash[:16]}... 무효화 완료 → 로컬 높이 {new_tip}")
    log(f"[경고] 캐시 DB에서 높이 {ancestor} 초과 항목 {removed}건 삭제 (정식 체인에서 다시 받음)")
    return "recovered", new_tip


DEFAULT_CHUNK_SIZE = 1000


def header_hash_from_hex(block_hex):
    """블록 hex의 앞 80바이트(헤더)를 double-SHA256 하고 역순 hex(표시용 블록 해시)로 반환."""
    raw = bytes.fromhex(block_hex.strip())
    if len(raw) < 80:
        raise ValueError(f"블록 데이터가 80바이트보다 짧음 ({len(raw)}바이트)")
    return hashlib.sha256(hashlib.sha256(raw[:80]).digest()).digest()[::-1].hex()


def verify_block_hex(height, block_hash, block_hex):
    """받은 블록 hex의 헤더 해시가 익스플로러가 알려 준 block_hash와 같은지 1차 검증. 다르면 ValueError."""
    if not is_block_hash(block_hash):
        raise ValueError(f"높이 {height}: 익스플로러 블록 해시 형식 오류: {str(block_hash)[:80]!r}")
    try:
        actual = header_hash_from_hex(block_hex)
    except ValueError as e:
        raise ValueError(f"높이 {height}: 블록 hex 해석 실패: {e}") from e
    if actual != block_hash.lower():
        raise ValueError(
            f"높이 {height}: 블록 헤더 해시 불일치 (헤더 계산 {actual}, 익스플로러 {block_hash.lower()})"
        )


async def fetch_block(session, api_base, height, semaphore, cache):
    """캐시 우선 조회. 없으면 API에서 가져와 캐시에 저장.

    반환: (block_hash, block_hex, from_cache)
    """
    cached = cache.get(height)
    if cached is not None:
        try:
            verify_block_hex(height, cached[0], cached[1])
            return cached[0], cached[1], True
        except ValueError as e:
            log(f"[{height}] [경고] 캐시 블록 검증 실패 ({e}) → 캐시 삭제 후 익스플로러에서 다시 받음")
            cache.delete(height)

    async with semaphore:
        block_hash = await get_block_hash(session, api_base, height)
        block_hex = await get_block_hex(session, api_base, block_hash)
    verify_block_hex(height, block_hash, block_hex)
    cache.put(height, block_hash, block_hex)
    return block_hash, block_hex, False


async def fetch_block_fresh(session, api_base, height, semaphore, cache):
    """캐시를 무시하고 익스플로러에서 현재 정식 블록을 받아 캐시에 저장한다."""
    async with semaphore:
        block_hash = await get_block_hash(session, api_base, height)
        block_hex = await get_block_hex(session, api_base, block_hash)
    verify_block_hex(height, block_hash, block_hex)
    cache.put(height, block_hash, block_hex)
    return block_hash, block_hex


async def refresh_stale_cached_block(session, api_base, height, semaphore, cache, block_hash, prefix):
    """캐시에서 온 블록의 해시가 익스플로러 현재 해시와 다르면 캐시를 버리고 다시 받는다.

    반환: (block_hash, block_hex 또는 None, from_cache, refreshed)
    """
    try:
        api_hash = await get_block_hash(session, api_base, height)
    except Exception as e:
        log(f"{prefix} [경고] 캐시 검증용 익스플로러 해시 조회 실패, 캐시 사용: {e}")
        return block_hash, None, True, False
    if not is_block_hash(api_hash) or api_hash.lower() == block_hash.lower():
        return block_hash, None, True, False
    log(
        f"{prefix} [경고] 오래된 캐시 감지: 캐시 해시 {block_hash[:16]}... != "
        f"익스플로러 해시 {api_hash[:16]}... → 캐시 삭제 후 다시 받음"
    )
    cache.delete(height)
    new_hash, new_hex = await fetch_block_fresh(session, api_base, height, semaphore, cache)
    return new_hash, new_hex, False, True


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
        local_tip = None
        if args.start_height is not None:
            start = max(1, args.start_height)
            log(f"[정보] 수동 지정 시작 높이: {start}")
            try:
                local_tip = get_local_tip_height(args.bitcoin_cli, args.chain)
            except Exception as e:
                log(f"[경고] 로컬 노드 높이 조회 실패: {e}")
        else:
            start = None

            # 1순위: 로컬 노드 현재 높이
            try:
                local_tip = get_local_tip_height(args.bitcoin_cli, args.chain)
                start = local_tip + 1
                log(f"[정보] 로컬 노드 높이: {local_tip} → 시작 높이: {start}")
            except Exception as e:
                log(f"[경고] 로컬 노드 높이 조회 실패: {e}")

        # 재구성(고아 블록) 검사: 로컬 tip 해시 vs 익스플로러 해시
        if local_tip is not None and local_tip > 0:
            status, local_tip = await check_and_recover_reorg(session, args, cache, local_tip)
            if status == "abort":
                cache.close()
                return 3
            if status == "recovered" and start > local_tip + 1:
                start = local_tip + 1
                log(f"[정보] 재구성 복구 후 시작 높이: {start}")

        if args.start_height is None:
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
        chunk_size = max(1, args.chunk_size)
        stop = False

        # 메모리 절감: 전체 범위를 한꺼번에 태스크로 만들지 않고 chunk_size 단위로 미리 받는다.
        for chunk_start in range(start, end + 1, chunk_size):
            if stop:
                break
            heights = list(range(chunk_start, min(chunk_start + chunk_size - 1, end) + 1))
            # 블록 hex를 병렬로 미리 가져온다 (순서 유지).
            tasks = [
                asyncio.create_task(fetch_block(session, args.api_base, h, semaphore, cache))
                for h in heights
            ]

            try:
                for height, task in zip(heights, tasks):
                    prefix = f"[{height}/{end}]"
                    try:
                        block_hash, block_hex, from_cache = await task
                        retried = False
                        if from_cache:
                            block_hash, fresh_hex, from_cache, retried = await refresh_stale_cached_block(
                                session, args.api_base, height, semaphore, cache, block_hash, prefix
                            )
                            if fresh_hex is not None:
                                block_hex = fresh_hex
                        result = submit_block(args.bitcoin_cli, args.chain, block_hex)
                        if result == "prev-blk-not-found" and from_cache and not retried:
                            log(
                                f"{prefix} [경고] 오래된 캐시 의심 (prev-blk-not-found, 캐시 해시 "
                                f"{block_hash[:16]}...) → 캐시 삭제 후 익스플로러에서 다시 받아 1회 재시도"
                            )
                            cache.delete(height)
                            block_hash, block_hex = await fetch_block_fresh(
                                session, args.api_base, height, semaphore, cache
                            )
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
                                stop = True
                                break
                    except asyncio.CancelledError:
                        stop = True
                        break
                    except Exception as e:
                        failed += 1
                        log(f"{prefix} ERROR: {e}")
                        if args.stop_on_error:
                            stop = True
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
        "--max-reorg-depth",
        type=int,
        default=DEFAULT_MAX_REORG_DEPTH,
        help=(
            "재구성 복구 시 공통 조상을 찾기 위해 뒤로 확인할 최대 블록 수 "
            f"(기본: {DEFAULT_MAX_REORG_DEPTH}, 초과 시 체인을 변경하지 않고 중단)"
        ),
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"블록을 미리 받아 두는 청크 크기 (기본: {DEFAULT_CHUNK_SIZE}, 메모리 사용량 제한)",
    )
    parser.add_argument(
        "--datadir",
        default=None,
        help="bitcoin-cli에 -datadir=<경로>로 전달 (미지정 시 전달하지 않음)",
    )
    parser.add_argument(
        "--rpcport",
        type=int,
        default=None,
        help="bitcoin-cli에 -rpcport=<포트>로 전달 (미지정 시 전달하지 않음)",
    )
    parser.add_argument(
        "--conf",
        default=None,
        help="bitcoin-cli에 -conf=<파일>로 전달 (미지정 시 전달하지 않음)",
    )
    parser.add_argument(
        "--cache-db",
        default=DEFAULT_CACHE_DB,
        help=f"SQLite 캐시 파일 경로 (기본: {DEFAULT_CACHE_DB})",
    )
    args = parser.parse_args()
    if args.max_reorg_depth <= 0:
        parser.error("--max-reorg-depth 는 1 이상이어야 합니다")
    if args.chunk_size <= 0:
        parser.error("--chunk-size 는 1 이상이어야 합니다")
    if args.concurrency <= 0:
        parser.error("--concurrency 는 1 이상이어야 합니다")
    global CLI_GLOBAL_OPTS
    CLI_GLOBAL_OPTS = build_cli_global_opts(args.datadir, args.rpcport, args.conf)

    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        log("\n[정보] 사용자 중단")
        return 130


if __name__ == "__main__":
    sys.exit(main())