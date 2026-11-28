#!/usr/bin/env python3
"""
BMB 양자 노출(공개키 노출) 스캐너

1단계(scan)  : 높이 0..END 블록을 getblock(verbosity=3)으로 훑으면서, 이미 지출된
               입력에서 공개키가 드러난 scriptPubKey 를 수집 (주소 재사용 탐지).
2단계(match) : dumptxoutset 파일의 UTXO 와 매칭 + P2PK/P2TR/베어 멀티시그(직접 노출) 집계.

사용 예 (PowerShell, 노드 bitcoind -bmbnet 실행 중):
  # HTTP RPC 권장 (대형 블록에서 더 안정적)
  python quantum_scan.py --dump utxo_h68000.dat --rpc-url http://127.0.0.1:8338/ --cookie $env:APPDATA\\Bitcoin\\bmbnet\\.cookie --concurrency 4

  # bitcoin-cli 방식
  python quantum_scan.py --dump utxo_h68000.dat --bitcoin-cli .\\build\\bin\\Debug\\bitcoin-cli.exe --concurrency 4
"""
import argparse
import base64
import collections
import csv
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# ---------------------------------------------------------------- UTXO 덤프 파서
def read_varint(b, p):
    n = 0
    while True:
        c = b[p]
        p += 1
        n = (n << 7) | (c & 0x7F)
        if c & 0x80:
            n += 1
        else:
            return n, p


def read_compact(b, p):
    c = b[p]
    p += 1
    if c < 253:
        return c, p
    if c == 253:
        return struct.unpack_from("<H", b, p)[0], p + 2
    if c == 254:
        return struct.unpack_from("<I", b, p)[0], p + 4
    return struct.unpack_from("<Q", b, p)[0], p + 8


def decompress_amount(x):
    if x == 0:
        return 0
    x -= 1
    e = x % 10
    x //= 10
    if e < 9:
        d = x % 9 + 1
        x //= 9
        n = x * 10 + d
    else:
        n = x + 1
    return n * (10**e)


P = 2**256 - 2**32 - 977


def decompress_key(prefix, x32):
    x = int.from_bytes(x32, "big")
    y = pow((pow(x, 3, P) + 7) % P, (P + 1) // 4, P)
    if (y & 1) != (prefix & 1):
        y = P - y
    return b"\x04" + x32 + y.to_bytes(32, "big")


def classify_raw(s):
    L = len(s)
    if L == 35 and s[0] == 33 and s[-1] == 0xAC:
        return "P2PK"
    if L == 67 and s[0] == 65 and s[-1] == 0xAC:
        return "P2PK"
    if L == 34 and s[0] == 0x51 and s[1] == 0x20:
        return "P2TR"
    if L == 22 and s[0] == 0x00 and s[1] == 0x14:
        return "P2WPKH"
    if L == 34 and s[0] == 0x00 and s[1] == 0x20:
        return "P2WSH"
    if L >= 37 and s[-1] == 0xAE:
        return "BARE_MULTISIG"
    if s and s[0] == 0x6A:
        return "OP_RETURN"
    return "OTHER"


def parse_dump(path):
    """header_dict 와 UTXO dict 리스트 반환"""
    b = open(path, "rb").read()
    assert b[:5] == b"utxo\xff", "UTXO 덤프 파일이 아닙니다"
    hdr = dict(
        version=struct.unpack_from("<H", b, 5)[0],
        net=b[7:11].hex(),
        base_hash=b[11:43][::-1].hex(),
        coins=struct.unpack_from("<Q", b, 43)[0],
    )
    p, n_done, utxos = 51, 0, []
    while n_done < hdr["coins"]:
        txid = b[p : p + 32][::-1].hex()
        p += 32
        n, p = read_compact(b, p)
        for _ in range(n):
            vout, p = read_compact(b, p)
            code, p = read_varint(b, p)
            amt, p = read_varint(b, p)
            amt = decompress_amount(amt)
            t, p = read_varint(b, p)
            if t == 0:
                spk = b"\x76\xa9\x14" + b[p : p + 20] + b"\x88\xac"
                p += 20
                typ = "P2PKH"
            elif t == 1:
                spk = b"\xa9\x14" + b[p : p + 20] + b"\x87"
                p += 20
                typ = "P2SH"
            elif t in (2, 3):
                spk = b"\x21" + bytes([t]) + b[p : p + 32] + b"\xac"
                p += 32
                typ = "P2PK"
            elif t in (4, 5):
                spk = b"\x41" + decompress_key(t, b[p : p + 32]) + b"\xac"
                p += 32
                typ = "P2PK"
            else:
                sz = t - 6
                spk = b[p : p + sz]
                p += sz
                typ = classify_raw(spk)
            utxos.append(
                dict(
                    txid=txid,
                    vout=vout,
                    height=code >> 1,
                    coinbase=code & 1,
                    sats=amt,
                    type=typ,
                    spk=spk,
                )
            )
            n_done += 1
    assert p == len(b), "파싱 후 파일 끝이 맞지 않습니다"
    return hdr, utxos


# ---------------------------------------------------------------- 주소 인코딩
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58check(ver, payload):
    d = bytes([ver]) + payload
    d += hashlib.sha256(hashlib.sha256(d).digest()).digest()[:4]
    n = int.from_bytes(d, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = B58[r] + s
    return "1" * (len(d) - len(d.lstrip(b"\0"))) + s


CH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _polymod(v):
    G = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    c = 1
    for x in v:
        t = c >> 25
        c = (c & 0x1FFFFFF) << 5 ^ x
        for i in range(5):
            if (t >> i) & 1:
                c ^= G[i]
    return c


def _convert(data, f, t):
    acc = bits = 0
    out = []
    for v in data:
        acc = (acc << f) | v
        bits += f
        while bits >= t:
            bits -= t
            out.append((acc >> bits) & ((1 << t) - 1))
    if bits:
        out.append((acc << (t - bits)) & ((1 << t) - 1))
    return out


def segwit_addr(hrp, ver, prog):
    data = [ver] + _convert(prog, 8, 5)
    const = 1 if ver == 0 else 0x2BC830A3
    hx = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    pm = _polymod(hx + data + [0] * 6) ^ const
    return hrp + "1" + "".join(
        CH[d] for d in data + [(pm >> 5 * (5 - i)) & 31 for i in range(6)]
    )


def spk_to_addr(spk, hrp="bc", p2pkh=0, p2sh=5):
    L = len(spk)
    if L == 25 and spk[:3] == b"\x76\xa9\x14" and spk[-2:] == b"\x88\xac":
        return b58check(p2pkh, spk[3:23])
    if L == 23 and spk[:2] == b"\xa9\x14" and spk[-1] == 0x87:
        return b58check(p2sh, spk[2:22])
    if L == 22 and spk[:2] == b"\x00\x14":
        return segwit_addr(hrp, 0, spk[2:])
    if L == 34 and spk[:2] == b"\x00\x20":
        return segwit_addr(hrp, 0, spk[2:])
    if L == 34 and spk[:2] == b"\x51\x20":
        return segwit_addr(hrp, 1, spk[2:])
    if spk[-1:] == b"\xac" and L in (35, 67):
        return "P2PK:" + spk[1:-1].hex()
    return "script:" + spk.hex()[:40]


# ---------------------------------------------------------------- RPC
class RPC:
    def __init__(self, cli, cli_args, url=None, cookie=None, timeout=600):
        self.cli = cli
        self.cli_args = cli_args
        self.url = url
        self.timeout = timeout
        self.auth = None
        if url and cookie:
            self.auth = base64.b64encode(open(cookie, "rb").read().strip()).decode()

    def call(self, method, *params, timeout=None):
        timeout = timeout if timeout is not None else self.timeout
        last_err = None
        for attempt in range(5):
            try:
                if self.url:
                    body = json.dumps(
                        {
                            "jsonrpc": "1.0",
                            "id": 1,
                            "method": method,
                            "params": list(params),
                        }
                    ).encode()
                    req = urllib.request.Request(
                        self.url,
                        body,
                        {
                            "Content-Type": "application/json",
                            "Authorization": "Basic " + self.auth,
                        },
                    )
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        r = json.loads(resp.read())
                    if r.get("error"):
                        raise RuntimeError(r["error"])
                    return r["result"]

                cmd = [self.cli] + self.cli_args + [method] + [str(x) for x in params]
                out = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=timeout,
                )
                if out.returncode:
                    raise RuntimeError(out.stderr.strip() or out.stdout.strip())
                s = out.stdout.strip()
                try:
                    return json.loads(s)
                except ValueError:
                    return s
            except Exception as e:
                last_err = e
                msg = str(e)[:200]
                print(
                    f"  [RPC 경고] {method}{params[:1]} 실패({attempt+1}/5): {msg}",
                    file=sys.stderr,
                    flush=True,
                )
                if attempt == 4:
                    raise RuntimeError(f"{method} 최종 실패: {last_err}") from last_err
                time.sleep(2 + attempt * 2)


# ---------------------------------------------------------------- 입력에서 공개키 노출 추출
def pushes(h):
    b = bytes.fromhex(h)
    p = 0
    out = []
    while p < len(b):
        op = b[p]
        p += 1
        if 1 <= op <= 75:
            n = op
        elif op == 76:
            n = b[p]
            p += 1
        elif op == 77:
            n = int.from_bytes(b[p : p + 2], "little")
            p += 2
        elif op == 78:
            n = int.from_bytes(b[p : p + 4], "little")
            p += 4
        else:
            continue
        out.append(b[p : p + n])
        p += n
    return out


def is_pk(x):
    return (len(x) == 33 and x[0] in (2, 3)) or (len(x) == 65 and x[0] == 4)


def script_has_keys(script):
    try:
        return any(is_pk(x) for x in pushes(script.hex()))
    except Exception:
        return False


def exposures_from_vin(vin):
    """반환: (category, spk_hex) 또는 None. vin 은 verbosity=3 형식(prevout 포함)."""
    pv = vin.get("prevout")
    if not pv:
        return None
    spk = pv.get("scriptPubKey") or {}
    typ = spk.get("type")
    if not typ:
        return None
    wit = vin.get("txinwitness") or []
    ssig = (vin.get("scriptSig") or {}).get("hex", "") or ""

    if typ == "pubkeyhash":
        ps = pushes(ssig) if ssig else []
        if ps and is_pk(ps[-1]):
            return "P2PKH_reused", spk["hex"]
    elif typ == "witness_v0_keyhash":
        if wit and is_pk(bytes.fromhex(wit[-1])):
            return "P2WPKH_reused", spk["hex"]
    elif typ == "scripthash":
        ps = pushes(ssig) if ssig else []
        if not ps:
            return None
        redeem = ps[-1]
        if len(redeem) == 22 and redeem[:2] == b"\x00\x14":  # P2SH-P2WPKH
            if wit and is_pk(bytes.fromhex(wit[-1])):
                return "P2SH-P2WPKH_reused", spk["hex"]
        elif len(redeem) == 34 and redeem[:2] == b"\x00\x20":  # P2SH-P2WSH
            if wit and script_has_keys(bytes.fromhex(wit[-1])):
                return "P2SH-P2WSH_script", spk["hex"]
        elif script_has_keys(redeem):
            return "P2SH_script", spk["hex"]
    elif typ == "witness_v0_scripthash":
        if wit and script_has_keys(bytes.fromhex(wit[-1])):
            return "P2WSH_script", spk["hex"]
    return None


# ---------------------------------------------------------------- 1단계: 스캔
LARGE_BLOCK_BYTES = 200_000  # 이 이상이면 단독 처리 + 긴 타임아웃


def _fetch_one(rpc, h, timeout):
    bh = rpc.call("getblockhash", h, timeout=60)
    blk = rpc.call("getblock", bh, 3, timeout=timeout)
    return h, blk


def _fetch_parallel(rpc, heights, conc, timeout):
    out = []
    if not heights:
        return out

    def one(h):
        return _fetch_one(rpc, h, timeout)

    with ThreadPoolExecutor(max_workers=conc) as ex:
        futs = {ex.submit(one, h): h for h in heights}
        for fut in as_completed(futs):
            h = futs[fut]
            try:
                out.append(fut.result())
            except Exception as e:
                print(f"  [오류] 블록 {h} fetch 실패: {e}", flush=True)
    return out


def scan(rpc, end_h, work, conc):
    state_f, data_f = work + ".state.json", work + ".exposed.jsonl"
    exposed = {}
    start = 0
    if os.path.exists(state_f) and os.path.exists(data_f):
        start = json.load(open(state_f, encoding="utf-8"))["next_height"]
        for line in open(data_f, encoding="utf-8"):
            r = json.loads(line)
            exposed.setdefault(r["spk"], r)
        print(f"[재개] 높이 {start} 부터, 기존 노출 스크립트 {len(exposed)}개")

    def process_block(h, blk):
        new_recs = []
        for tx in blk.get("tx") or []:
            for vin in tx.get("vin") or []:
                e = exposures_from_vin(vin)
                if e and e[1] not in exposed:
                    rec = dict(
                        spk=e[1],
                        cat=e[0],
                        first_height=h,
                        txid=tx.get("txid", ""),
                    )
                    exposed[e[1]] = rec
                    new_recs.append(rec)
        return new_recs

    t0 = time.time()
    last_print = 0
    print(f"  스캔 시작: 높이 {start} ~ {end_h}  (concurrency={conc})", flush=True)

    with open(data_f, "a", encoding="utf-8") as out:
        h = start
        while h <= end_h:
            chunk_small = []
            large_height = None
            while h <= end_h and len(chunk_small) < max(1, conc * 4):
                try:
                    bh = rpc.call("getblockhash", h, timeout=30)
                    hdr = rpc.call("getblockheader", bh, timeout=30)
                    sz = hdr.get("size") or 0
                except Exception as e:
                    print(f"  [경고] header {h} 실패: {e}", flush=True)
                    sz = 0

                if sz >= LARGE_BLOCK_BYTES:
                    large_height = h
                    h += 1
                    break
                chunk_small.append(h)
                h += 1

            results = []
            if chunk_small:
                results.extend(
                    _fetch_parallel(rpc, chunk_small, conc, rpc.timeout)
                )

            if large_height is not None:
                print(
                    f"  [대형블록] 높이 {large_height} → 단독 처리 timeout=1800s",
                    flush=True,
                )
                try:
                    results.append(_fetch_one(rpc, large_height, 1800))
                except Exception as e:
                    print(f"  [오류] 블록 {large_height} 스킵: {e}", flush=True)
                    json.dump(
                        {
                            "next_height": large_height + 1,
                            "last_error": str(e)[:300],
                        },
                        open(state_f, "w", encoding="utf-8"),
                    )

            results.sort(key=lambda x: x[0])
            for height, blk in results:
                try:
                    new_recs = process_block(height, blk)
                    for rec in new_recs:
                        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                except Exception as e:
                    print(f"  [오류] 블록 {height} 파싱/처리 실패: {e}", flush=True)

                json.dump(
                    {"next_height": height + 1},
                    open(state_f, "w", encoding="utf-8"),
                )

                now = time.time()
                if now - last_print >= 2 or height >= end_h:
                    last_print = now
                    done = max(1, height + 1 - start)
                    total = end_h + 1 - start
                    el = now - t0
                    eta = el / done * (total - done) if done else 0
                    print(
                        f"  높이 {height}/{end_h}  노출스크립트 {len(exposed)}  "
                        f"경과 {el/60:.1f}분  남은시간 ~{eta/60:.1f}분",
                        flush=True,
                    )

    return exposed


# ---------------------------------------------------------------- 2단계: 매칭/리포트
def report(hdr, utxos, exposed, outdir, hrp, p2pkh, p2sh, scan_end):
    os.makedirs(outdir, exist_ok=True)
    total_sats = sum(u["sats"] for u in utxos if u["type"] != "OP_RETURN")
    rows = []
    for u in utxos:
        cat = None
        if u["type"] == "P2PK":
            cat = "P2PK"
        elif u["type"] == "P2TR":
            cat = "P2TR"
        elif u["type"] == "BARE_MULTISIG":
            cat = "BARE_MULTISIG"
        else:
            e = exposed.get(u["spk"].hex())
            if e:
                cat = e["cat"]
        if cat:
            u["cat"] = cat
            u["addr"] = spk_to_addr(u["spk"], hrp, p2pkh, p2sh)
            u["first_exposed"] = exposed.get(u["spk"].hex(), {}).get(
                "first_height", ""
            )
            rows.append(u)

    by = collections.defaultdict(lambda: [0, 0, set()])
    for r in rows:
        x = by[r["cat"]]
        x[0] += 1
        x[1] += r["sats"]
        x[2].add(r["addr"])

    exposed_sats = sum(r["sats"] for r in rows)
    summ = dict(
        base_hash=hdr["base_hash"],
        coins=hdr["coins"],
        scan_end_height=scan_end,
        total_bmb=total_sats / 1e8,
        exposed_total_utxos=len(rows),
        exposed_total_bmb=exposed_sats / 1e8,
        exposed_pct_of_supply=round(100 * exposed_sats / total_sats, 4)
        if total_sats
        else 0,
        by_category={
            k: dict(utxos=v[0], addresses=len(v[2]), bmb=v[1] / 1e8)
            for k, v in sorted(by.items())
        },
    )
    json.dump(
        summ,
        open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8"),
        indent=1,
        ensure_ascii=False,
    )
    with open(
        os.path.join(outdir, "exposed_utxos.csv"),
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as f:
        w = csv.writer(f)
        w.writerow(
            [
                "category",
                "address",
                "bmb",
                "txid",
                "vout",
                "utxo_height",
                "coinbase",
                "first_exposed_height",
            ]
        )
        for r in sorted(rows, key=lambda r: -r["sats"]):
            w.writerow(
                [
                    r["cat"],
                    r["addr"],
                    f"{r['sats']/1e8:.8f}",
                    r["txid"],
                    r["vout"],
                    r["height"],
                    r["coinbase"],
                    r["first_exposed"],
                ]
            )
    agg = collections.defaultdict(lambda: [0, 0, ""])
    for r in rows:
        a = agg[r["addr"]]
        a[0] += r["sats"]
        a[1] += 1
        a[2] = r["cat"]
    with open(
        os.path.join(outdir, "exposed_addresses.csv"),
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as f:
        w = csv.writer(f)
        w.writerow(["address", "category", "bmb", "utxo_count"])
        for ad, (s, c, cat) in sorted(agg.items(), key=lambda kv: -kv[1][0]):
            w.writerow([ad, cat, f"{s/1e8:.8f}", c])
    print(json.dumps(summ, indent=1, ensure_ascii=False))
    print(
        f"\n저장 위치: {os.path.abspath(outdir)}  "
        f"(summary.json, exposed_utxos.csv, exposed_addresses.csv)"
    )


def main():
    ap = argparse.ArgumentParser(description="BMB 공개키 노출 스캐너")
    ap.add_argument("--dump", required=True, help="dumptxoutset 로 만든 .dat 파일")
    ap.add_argument(
        "--bitcoin-cli", default=r".\build\bin\Debug\bitcoin-cli.exe"
    )
    ap.add_argument(
        "--cli-args",
        default="-bmbnet",
        help="bitcoin-cli 에 항상 붙일 인자 (기본 -bmbnet)",
    )
    ap.add_argument(
        "--end-height", type=int, help="스캔 끝 높이 (기본: 덤프의 base 높이)"
    )
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument(
        "--rpc-url",
        help="선택: 직접 HTTP RPC 사용 (예 http://127.0.0.1:8338/) - 훨씬 빠름/안정적",
    )
    ap.add_argument("--cookie", help="--rpc-url 사용 시 .cookie 파일 경로")
    ap.add_argument("--out", default="quantum_out")
    ap.add_argument("--hrp", default="bc")
    ap.add_argument("--p2pkh-ver", type=int, default=0)
    ap.add_argument("--p2sh-ver", type=int, default=5)
    ap.add_argument(
        "--skip-scan",
        action="store_true",
        help="스캔 생략 (직접 노출 P2PK/P2TR 만 집계)",
    )
    ap.add_argument(
        "--rpc-timeout",
        type=int,
        default=600,
        help="일반 블록 RPC 타임아웃 초 (기본 600, 대형 블록은 자동 1800)",
    )
    a = ap.parse_args()

    print("[1/3] UTXO 덤프 파싱 ...")
    hdr, utxos = parse_dump(a.dump)
    print(f"      base_hash={hdr['base_hash']} 코인={len(utxos)}")
    exposed = {}
    end_h = a.end_height
    if not a.skip_scan:
        if a.rpc_url and not a.cookie:
            print(
                "[오류] --rpc-url 사용 시 --cookie 경로가 필요합니다.",
                file=sys.stderr,
            )
            sys.exit(1)
        rpc = RPC(
            a.bitcoin_cli,
            a.cli_args.split(),
            a.rpc_url,
            a.cookie,
            timeout=a.rpc_timeout,
        )
        base_h = rpc.call("getblockheader", hdr["base_hash"])["height"]
        end_h = base_h if end_h is None else end_h
        print(f"      덤프 높이={base_h}, 스캔 끝 높이={end_h}")
        if end_h != base_h:
            print(
                "  [경고] 덤프 높이와 스캔 높이가 다릅니다. "
                "결과가 서로 다른 시점이 섞입니다."
            )
        if not a.rpc_url:
            print(
                "  [안내] --rpc-url + --cookie 사용을 권장합니다 "
                "(대형 블록에서 cli 방식보다 안정적)."
            )
        os.makedirs(a.out, exist_ok=True)
        print(
            "[2/3] 체인 스캔 (중단되면 같은 명령으로 재실행하면 이어서 진행) ..."
        )
        work = os.path.join(a.out, f"scan_{hdr['base_hash'][:12]}_{end_h}")
        exposed = scan(rpc, end_h, work, a.concurrency)
    print("[3/3] 매칭 및 리포트 ...")
    report(hdr, utxos, exposed, a.out, a.hrp, a.p2pkh_ver, a.p2sh_ver, end_h)


if __name__ == "__main__":
    main()
