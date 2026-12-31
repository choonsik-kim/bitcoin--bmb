# Bitcoin Core – BMB (BTCMobick) Hardfork

**Language:** English | [한국어](./README.ko.md)

This project is a fork of Bitcoin Core for running a local full node of the **BMB (BTCMobick) public network**.
Use the `-bmbnet` option to run a node of this independent chain.

- Repository: [https://github.com/choonsik-kim/bitcoin--bmb](https://github.com/choonsik-kim/bitcoin--bmb)
- Reference explorers / API: [https://blockchain.mobick.info](https://blockchain.mobick.info), [https://explorer.mobick.info](https://explorer.mobick.info)
- Three-chain operations overview: [docs/README-3chains.md](docs/README-3chains.md) (Korean)

---

## Goals

1. Add a **BMBNET** chain type to Bitcoin Core
2. Match the genesis block and consensus parameters to the BMB public network
3. Fetch blocks from the Esplora API and sync them with `submitblock`
4. Handle consensus issues such as the special issuance at height 1 and the difficulty change after height 52,501, and achieve a **full sync**

---

## Network parameters (summary)

| Item | Value |
|------|-------|
| Chain option | `-bmbnet` (same as `-chain=bmbnet`) |
| Magic bytes | `0x1e0b1e0b` |
| P2P port | `8338` |
| RPC port | `8337` (code default) |
| Address / signature formats | Same as Bitcoin mainnet (P2PKH ver=0, P2SH ver=5, HRP `bc`) |
| Genesis hash | `000000002f614682...` (matches the public network) |

Example data directories:

```text
Windows: %APPDATA%\Bitcoin\bmbnet\
Linux:   ~/.bitcoin/bmbnet/
```

This tree also contains a second custom chain, `-gncnet` (a local copy of the legacy BTCMobick chain). See [Linux (legacy BTCMobick copy chain)](#linux-legacy-btcmobick-copy-chain) below.

---

## Main modified files

| File | Change |
|------|--------|
| `src/util/chaintype.h` / `.cpp` | `BMBNET` enum and string mapping |
| `src/chainparamsbase.cpp` | Registers the `-bmbnet` option (and `-gncnet`) |
| `src/kernel/chainparams.cpp` / `.h` | `CBMBParams` (genesis, magic, port, BIP34/65/66/CSV activation height 1, `nMinimumChainWork`, etc.) |
| `src/validation.cpp` / `.h` | Height-1 coinbase cap (19,687,503.125 BMB + fees), bmbnet 3.125 BMB halving subsidy, `check_pow` propagation |
| `src/rpc/mining.cpp` | Sets `check_pow` on the `submitblock` path from `fAllowSubmitBlockSkipPoW` (bmbnet: `false`, so `nBits`/DAA is checked) |
| `src/pow.cpp` | Exact Bitcoin ABC `aserti3-2d` ASERT for bmbnet from height 52,501 |

---

## Build (Windows example)

Requirements: Visual Studio 2026 (or a compatible C++ workload), CMake.

Dependencies: the Windows build obtains dependencies through `vcpkg`. Install vcpkg together with the Visual Studio "Desktop development with C++" workload and set the `VCPKG_ROOT` environment variable to the vcpkg directory (see [doc/build-windows.md](doc/build-windows.md)). For the sync script, install `aiohttp` into Python with `pip install -r requirements.txt`.

```powershell
# From the project root (adjust the preset name to your environment)
cmake --preset vs2026
cmake --build build --config Debug
# For production use
cmake --build build --config Release
```

Example binaries:

```text
.\build\bin\Debug\bitcoind.exe
.\build\bin\Debug\bitcoin-cli.exe
```

---

## Running the node

```powershell
.\build\bin\Debug\bitcoind.exe -bmbnet
```

Check status:

```powershell
.\build\bin\Debug\bitcoin-cli.exe -bmbnet getblockchaininfo
```

**Note:** A Debug build is enough for development and sync verification.
For long-running production use, a Release build is recommended (speed and memory).

---

## Block sync (`sync_bmb_blocks.py`)

Fetches block hex from the [Esplora API](https://blockchain.mobick.info) and injects it into the local node with `submitblock`.

### Features

- Reuses an `aiohttp` session, with concurrency control (`--concurrency`)
- SQLite cache (`sync_bmb_blocks_cache.sqlite`) to minimize API calls on reruns
- **Automatic start height** (when `--start-height` is omitted)
  1. Local node `getblockcount` + 1
  2. If that fails, maximum height in the cache DB + 1
  3. If neither is available, start from 1
- Large blocks are submitted with `bitcoin-cli -stdin submitblock` (avoids command-line length limits)
- **Automatic reorg recovery**: before syncing, the script compares the local tip hash with the explorer hash at the same height. If they differ, it walks back up to `--max-reorg-depth` blocks (default 50) to find the common ancestor, invalidates the orphan block with `invalidateblock`, deletes that range from the cache DB, and downloads the canonical chain again. If the tip hash lookup fails or no common ancestor is found within the range, it stops **without changing the chain** and exits with **code 3**.
- **First-pass block hash check**: the 80-byte header of each block hex received from the explorer (or the cache) is double-SHA256 hashed; if it does not match the block hash reported by the explorer, the block is not submitted and is recorded as a failure.
- Lower memory use: the range is prefetched in chunks of `--chunk-size` blocks (default 1000).
- Exit codes: `0` success, `1` explorer tip lookup failed, `2` some block submissions failed, `3` safe stop after a reorg check/recovery failure, `130` interrupted by the user
- Node path options: `--datadir`, `--rpcport`, `--conf` are forwarded to `bitcoin-cli` only when given (otherwise behavior is unchanged and the default path/conf is used).

### Usage examples

```powershell
# Resume automatically from the block after the local tip (recommended)
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --concurrency 5

# Manual start height
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --start-height 68278 --concurrency 5
```

It is normal for the cache file to grow large (hundreds of MB). Block hex for heights already downloaded is not requested from the API again.

---

## Linux (Ubuntu) build and sync

Procedure verified on Ubuntu 26.04. Unlike the Windows example's `build\bin\Debug\*.exe`, Linux binaries are created in `build/bin/`.

### Dependencies

```bash
sudo apt install cmake pkgconf libevent-dev libboost-dev libsqlite3-dev
```

The default CMake configuration uses `ENABLE_IPC=ON`, which requires Cap'n Proto. To use IPC (multi-process), also run `sudo apt install capnproto libcapnp-dev`. If you do not need IPC, you can disable it at configure time with `-DENABLE_IPC=OFF`. The successful build on this machine was done with the default (`ENABLE_IPC=ON`) after installing Cap'n Proto.

### Build

```bash
cmake -B build
# If IPC is not used: cmake -B build -DENABLE_IPC=OFF
cmake --build build -j8
```

Binaries: `build/bin/bitcoind`, `build/bin/bitcoin-cli`

### Data directory

The default path is `~/.bitcoin`, and bmbnet uses the `bmbnet/` subdirectory under it. Chains started without `-datadir` share this default path.

To keep the data on another disk, a symbolic link is the simplest option. If the data is not in the default path, pass `--datadir` (and if needed `--rpcport`, `--conf`) to the script, or use a symbolic link to run it without extra options.

```bash
# Example: keep the data on the HDD and link it to the default path
mkdir -p /mnt/hdd/bmb-data
ln -s /mnt/hdd/bmb-data ~/.bitcoin
```

You can also use `bitcoind -bmbnet -datadir=/mnt/hdd/bmb-data`. In that case, `bitcoin-cli` needs the same `-datadir`.

### Running the node

With this fork's defaults, the bmbnet P2P port is 8338 and the RPC port is 8337. **Keep P2P 8338 as is, since it is the chain's default port**; the RPC default is 8337. You can also set RPC explicitly in `bitcoin.conf` in the data directory. (If you use the `~/.bitcoin` symbolic link, the actual file is, for example, `/mnt/hdd/bmb-data/bitcoin.conf`.)

```conf
[bmbnet]
rpcport=8337
```

`bitcoin-cli -bmbnet` and `sync_bmb_blocks.py` do not hardcode the port and read the same conf file, so no extra arguments are needed. `-listen=0` is no longer required.

```bash
./build/bin/bitcoind -bmbnet -daemon
./build/bin/bitcoin-cli -bmbnet getblockchaininfo
```

Expected listening state: P2P on `0.0.0.0:8338` (and `[::]:8338`), RPC on `127.0.0.1:8337` and `[::1]:8337`. (`127.0.0.1:8339` may also be open for the default onion binding.)

When running `quantum_scan.py` with `--rpc-url` in an environment using this conf, use `http://127.0.0.1:8337/`. Pointing it at the P2P port 8338 will not connect.

### Sync script

Ubuntu often blocks `pip` installs into the system Python. Use a virtual environment.

```bash
python3 -m venv ~/ds
source ~/ds/bin/activate
pip install -r requirements.txt   # aiohttp>=3.8,<4
```

`sync_bmb_blocks_cache.sqlite` is not the node data folder; it is a SQLite cache of block hex. You can copy and reuse a cache file already downloaded on another computer. However, the cache alone does not fill the node's chainstate.

Start height (when `--start-height` is omitted):

1. Local node `getblockcount` + 1
2. If querying the node fails, maximum height in the cache DB + 1
3. If neither is available, start from 1

On a new node (height 0), the script starts from **1** even if the cache is full. If it skipped to the end height of the cache, `submitblock` would fail because the parent blocks are missing.

The default for `--cache-db` is `sync_bmb_blocks_cache.sqlite` in the current working directory, so specifying the path explicitly is recommended.

```bash
~/ds/bin/python sync_bmb_blocks.py \
  --bitcoin-cli ./build/bin/bitcoin-cli \
  --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
  --concurrency 5
# For a non-default data directory or RPC port:
#   --datadir /mnt/hdd/bmb-data --rpcport 8337
```

Background run examples:

```bash
# systemd --user (may stop when you log out)
systemd-run --user --unit=bmb-sync \
  --property=StandardOutput=append:/mnt/hdd/bmb-data/sync.log \
  --property=StandardError=append:/mnt/hdd/bmb-data/sync.log \
  ~/ds/bin/python /path/to/bitcoin--bmb/sync_bmb_blocks.py \
    --bitcoin-cli /path/to/bitcoin--bmb/build/bin/bitcoin-cli \
    --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
    --concurrency 5

# or
nohup ~/ds/bin/python sync_bmb_blocks.py \
  --bitcoin-cli ./build/bin/bitcoin-cli \
  --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
  --concurrency 5 >> /mnt/hdd/bmb-data/sync.log 2>&1 &
```

Check progress / stop:

```bash
tail -f /mnt/hdd/bmb-data/sync.log
./build/bin/bitcoin-cli -bmbnet getblockcount
systemctl --user status bmb-sync   # if started with systemd
systemctl --user stop bmb-sync
./build/bin/bitcoin-cli -bmbnet stop
```

Example verified on Ubuntu (2026-12-01): using a cache from earlier work (heights 1–68,334, with 553 gaps in the 1,646–5,000 range filled via the API), the bulk sync completed up to height 68,706. Chain data about 395MB, `initialblockdownload: false`. The tip may have grown since then.

### macOS build

Use Homebrew and CMake (see [doc/build-osx.md](doc/build-osx.md) for details).

```bash
brew install cmake boost pkgconf libevent sqlite capnp
cmake -B build -DENABLE_IPC=OFF   # if IPC is not needed
cmake --build build -j$(sysctl -n hw.ncpu)
python3 -m venv ~/ds && ~/ds/bin/pip install -r requirements.txt
./build/bin/bitcoind -bmbnet -daemon
```

The default data directory on macOS is `~/Library/Application Support/Bitcoin/bmbnet/`. The macOS build has not yet been verified directly in this repository.

### Path differences between Windows and Linux

| Item | Windows | Linux |
|------|---------|-------|
| Binaries | `.\build\bin\Debug\bitcoind.exe` (or Release) | `./build/bin/bitcoind` |
| Default data directory | `%APPDATA%\Bitcoin\bmbnet\` | `~/.bitcoin/bmbnet/` |
| Script | `python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe` | `python` from the venv, `--bitcoin-cli ./build/bin/bitcoin-cli` |

---


## Linux (legacy BTCMobick copy chain)

A chain type for locally reconstructing the **legacy BTCMobick chain**, which split off from the Bitcoin mainnet ledger.
Explorer: [https://explorer.mobick.info:444](https://explorer.mobick.info:444) (btc-rpc-explorer, no mempool).

It is separate from the New Bedford public network (`-bmbnet`). This chain type is for local copies and research; its seeds are empty, so it does not automatically connect to a public P2P network.

### Verified facts (2026-12-01, explorer.mobick.info:444)

- Genesis hash: `000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f` (same as Bitcoin mainnet)
- Genesis header: `nVersion=1`, merkle `4a5e1e4baab89f3a...`, `nTime=1231006505`, `nBits=0x1d00ffff`, `nNonce=2083236893`. The hash above was recomputed directly with double-SHA256 of the header and confirmed to match.
- The height-1 hash `00000000839a8e6886ab5951d76f411475428afc90947ee320161bbf18eb6048` is also the same as Bitcoin block 1.
- The height 556,759 hash `0000000000000000000df0afc4e31685f7ee206bf210972163bcaf5800748bf5` is the same as Bitcoin's 10th-anniversary block. Up to this point, the Bitcoin ledger is shared.
- **Height 556,760** is the first independent block. Hash `000000000031e5a024208c82271d3cd38be831d7655fe46173d4f48040e7900b`, `nBits=0x1d00ffff` (difficulty reset to 1), 1 transaction. It differs from Bitcoin block 556,760.
- Explorer tip (at the time of lookup): height 859,697, hash `0000000000000240cadf7b7617b1a253ebe0165e017d9b8b2ee39395775a859b`.
- Address format: since the genesis payout address is `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`, base58/bech32 are assumed to be the same as Bitcoin mainnet.

Public sources (whitepaper, media) also describe it as a hard fork on 2019-01-03 at height 556,759. Some articles say that spending UTXOs created before 556,760 is prohibited (not verified in code).

### Values assigned to this copy (not official values)

The **magic bytes and P2P/RPC ports** of the original BTCMobick source could not be confirmed from public sources. Local values were assigned so that they do not overlap with known existing chains.

| Item | Value | Notes |
|------|-------|-------|
| Chain name / flag | `gncnet` / `-gncnet` | Same as `-chain=gncnet` |
| Data directory subdirectory | `gncnet/` | e.g. `/mnt/hdd/gncnet-data/gncnet/` (when `-datadir` is used) |
| Magic bytes `pchMessageStart` | `0xfb 0x4d 0x4b 0x4f` | Locally assigned. Different from Bitcoin `f9beb4d9`, bmbnet `1e0b1e0b`, etc. |
| P2P port | `18538` | Locally assigned. Different from main 8333, bmbnet 8338, testnet 18333, etc. |
| RPC port | `18537` | Assigned differently from P2P (so they do not collide, as with the bmbnet defaults) |
| Genesis hash | `000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f` | Verified |
| Seeds | None (`vSeeds`/`vFixedSeeds` empty) | To avoid accidentally connecting to a public network |

Comparison with existing ports:

| Chain | P2P | RPC (default) | Magic |
|-------|-----|---------------|-------|
| Bitcoin main | 8333 | 8332 | `f9beb4d9` |
| testnet3 | 18333 | 18332 | (testnet magic) |
| signet | 38333 | 38332 | (signet magic) |
| testnet4 | 48333 | 48332 | `1c163f28` |
| regtest | 18444 | 18443 | `fabfb5da` |
| bmbnet | 8338 | code default 8337 | `1e0b1e0b` |
| **gncnet** | **18538** | **18537** | **`fb4d4b4f`** |

If the original network uses the same ports as Bitcoin, such as 8333, it would conflict with Bitcoin mainnet on the same machine, so this copy intentionally uses different ports. Once the official magic/ports are confirmed, the code can be aligned with them.

### Run example (separate datadir and ports from the bmbnet node)

Do not touch the running `-bmbnet` node (`/mnt/hdd/bmb-data`, RPC 8337).

```bash
./build-gncnet/bin/bitcoind -gncnet -datadir=/mnt/hdd/gncnet-data -daemon
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data getblockchaininfo
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data getblockhash 0
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data stop
```

### Difficulty checks (gncnet only skips the nBits comparison)

In this repository, `submitblock` on gncnet skips only the check that the header's `nBits` equals `GetNextWorkRequired` (`bad-diffbits`); it always checks that the block hash meets that difficulty target (`high-hash`). This nBits-comparison skip now applies only to gncnet. bmbnet sets `fAllowSubmitBlockSkipPoW = false`, so its `submitblock` checks both the nBits comparison and hash PoW, and the default chain (no flag) checks both as well.

In addition, the BMB ASERT calculation in `GetNextWorkRequired` after height 52,501 applies only to chains where the consensus flag `fBmbASERT` is enabled (currently only bmbnet). gncnet has this flag disabled, so in the shared pre-fork range it computes the Bitcoin difficulty rules. The difficulty reset at 556,760 does not match the Bitcoin DAA, so **the path that receives blocks over P2P (`check_pow=true`) can still hit `bad-diffbits`.** For local copies, use `submitblock`, which on gncnet still skips only the nBits comparison.

### Unverified items and sync caveats

- **Official magic bytes, official P2P/RPC ports**: unverified. Based on the judgment that they are not published, the arbitrary values above (`fb4d4b4f`, 18538/18537) are kept.
- **nMinimumChainWork, checkpoints**: unverified (left empty).
- **Difficulty adjustment algorithm after 556,760**: unverified. Only the reset of `nBits` to `0x1d00ffff` right after the fork was confirmed.
- **Activation heights of post-fork BIPs such as Taproot**: unverified. Pre-fork BIPs (34/65/66/CSV/SegWit) were copied from Bitcoin mainnet heights to match the shared range.
- The rule **prohibiting spending of UTXOs created before 556,760** is not implemented. If no historical block contains such a spend, syncing may not be affected, but new transaction policy may differ from the original network.
- Post-fork consensus differences other than difficulty, such as timestamps, block size/weight, and signature hashes, are also unverified because there is no official source.
- The script for reconstructing all legacy-chain blocks is a separate task.

---

## Issues resolved during sync

| Stage | Problem | Fix |
|-------|---------|-----|
| Genesis | scriptSig length, merkle root, and hash mismatch | Built the coinbase manually from JSON, then verified the hash |
| Height 1 | Large issuance for a public-goods purpose → `bad-cb-amount` | Height-1 coinbase capped at 19,687,503.125 BMB + fees in `ConnectBlock` (`GetBmbCoinbaseRewardLimit`) |
| Large blocks | WinError 206 (command-line length) | `-stdin` for `submitblock` |
| 52,501+ | Per-block difficulty adjustment (ASERT) → `bad-diffbits` | Exact `aserti3-2d` in `CalculateASERT`; bmbnet `submitblock` checks `nBits`/DAA again (`fAllowSubmitBlockSkipPoW = false`) |
| Full sync | IBD completed | Confirmed `initialblockdownload: false` |

**Note:** On bmbnet, `submitblock` now checks both the nBits comparison (`bad-diffbits`) and hash PoW (`high-hash`). gncnet still skips only the nBits comparison and always checks hash PoW. The default chain checks both.
See [bmbnet consensus updates (stages 1 and 2, 2026-12-27)](#bmbnet-consensus-updates-stages-1-and-2-2026-12-27).

---

## Quantum exposure scan (`quantum_scan.py`)

An analysis tool similar to [Wicked Smart Bitcoin – Quantum Exposure](https://wickedsmartbitcoin.com/quantum_exposure).
It collects **scriptPubKeys whose public keys were revealed in already-spent inputs**, then matches them against the UTXO set from `dumptxoutset` to total the remaining (exposed) balance.

### Preparation

```powershell
# UTXO snapshot while the node is running (example height: 68000)
.\build\bin\Debug\bitcoin-cli.exe -bmbnet dumptxoutset %APPDATA%\Bitcoin\bmbnet\utxo_h68000.dat
```

### Run (HTTP RPC recommended)

```powershell
python quantum_scan.py `
  --dump %APPDATA%\Bitcoin\bmbnet\utxo_h68000.dat `
  --rpc-url http://127.0.0.1:8337/ `
  --cookie %APPDATA%\Bitcoin\bmbnet\.cookie `
  --concurrency 4
```

### How it works

1. Parse the UTXO dump
2. Scan the chain (`getblock` verbosity=3) – after an interruption, **resume** by running the same command again
3. Matching report → `quantum_out/summary.json`, `exposed_utxos.csv`, `exposed_addresses.csv`

### Large blocks

Some blocks (e.g. height 4868, about 700KB with more than 20,000 outputs) produce very large `getblock … 3` JSON.
The script processes blocks with `size ≥ 200KB` **one at a time, with a 1800-second timeout**.
Using `--rpc-url` + `--cookie` is recommended where possible.

---

## bmbnet consensus updates (stages 1 and 2, 2026-12-27)

The temporary sync workarounds on bmbnet have been replaced with the actual consensus rules. Unless noted otherwise, these changes apply only to bmbnet; the Bitcoin chains and gncnet are not affected.

### Exact ASERT (`aserti3-2d`)

`CalculateASERT()` in `src/pow.cpp` was replaced with the standard Bitcoin ABC `aserti3-2d` integer polynomial implementation (no floating point). From height 52,501, bmbnet (`fBmbASERT`) computes `nBits` for every block with this function, anchored at height 52,500 (`nBits=0x1a01a53d`, target spacing 600 seconds, half-life 172,800 seconds = 2 days).

Verification against the real chain: heights 1–52,500 matched 52,500/52,500 and heights 52,501–72,379 matched 19,879/19,879, with **0 `nBits` mismatches**.

### Height-1 coinbase cap and subsidy from height 2

In `src/validation.cpp` / `src/validation.h`, the former unlimited height-1 exception was replaced by a cap. `GetBmbCoinbaseRewardLimit()` limits the height-1 coinbase to **19,687,503.125 BMB + fees** (`bad-cb-amount` above that).

From height 2, `fBmbSubsidySchedule = true` makes `GetBlockSubsidy()` return **`3.125 BMB >> (nHeight / 210000)`**, halving every 210,000 blocks. The Bitcoin chains and gncnet do not set this flag.

### `submitblock` difficulty check on bmbnet

`src/kernel/chainparams.cpp` now sets bmbnet `fAllowSubmitBlockSkipPoW = false`. The `submitblock` path therefore checks that the header `nBits` equals `GetNextWorkRequired` (`bad-diffbits`), as well as hash PoW (`high-hash`). gncnet keeps `fAllowSubmitBlockSkipPoW = true` (provisional).

### Verification

- `test_bitcoin`: all `bmb*` tests (23) and `pow_tests` (20) passed.
- The bmbnet functional tests `feature_height1_cb_exception_bmbnet.py` and `feature_submitblock_pow_guard_bmbnet.py` passed.
- On an isolated temporary node, resubmitting blocks 1–72,390 with `submitblock` finished with 0 failures, and at height 72,390 the UTXO set hashes (`hash_serialized_3`, `muhash`) matched the running node exactly.

---

## Reference values for verifying your ledger

After syncing, compare the reference values below with your own node's results to confirm that **the ledger your node built and verified itself** is in the same state, instead of relying on an explorer page.

Reference height **72,484** (2026-12-28; blocks 1–72,484 were re-injected with `submitblock` into an isolated `/tmp` node and compared with the existing running node):

| Item | Value |
|------|-------|
| Height | `72484` |
| `bestblockhash` | `000000000000020bb2185ee2a4836ae6c4dfce3110ddebbb1b9ece20938691fd` |
| `chainwork` | `000000000000000000000000000000000000000000000063f404510e834a0867` |
| `hash_serialized_3` | `bcec15aa61477d28b29ded25cd3964ce147a6f0991c45f24c40ce81b8f722793` |
| `muhash` | `fa58a82e3c93913adb543c225260d3b517aa08e37da25291f8c9d3dd1a991736` |
| `total_amount` | `19914012.5` BMB |
| `txouts` | `473549` |

Comparison commands:

Querying the ledger at a specific height requires `coinstatsindex`, which is disabled by default. Stop the existing node and restart it with your existing options plus `-coinstatsindex=1`. Alternatively, add `coinstatsindex=1` under `[bmbnet]` in `bitcoin.conf` and restart with your existing options. This requires a version that includes the fix accounting for the initial bmbnet distribution at height 1 in this index.

```bash
./build/bin/bitcoin-cli -bmbnet getindexinfo coinstatsindex
```

Once `best_block_height` for `coinstatsindex` is at least 72484, compare with the following commands:

```bash
./build/bin/bitcoin-cli -bmbnet getblockhash 72484
./build/bin/bitcoin-cli -bmbnet getblockheader 000000000000020bb2185ee2a4836ae6c4dfce3110ddebbb1b9ece20938691fd
./build/bin/bitcoin-cli -bmbnet gettxoutsetinfo muhash 72484
```

`hash_serialized_3` cannot query a specific past height. To compare without the index, create a separate new node and sync it with `sync_bmb_blocks.py --start-height 1 --end-height 72484` (also specify the appropriate `--bitcoin-cli`, `--datadir`, and `--rpcport` options). After confirming that the temporary node is exactly at height 72484, run `gettxoutsetinfo hash_serialized_3` and `gettxoutsetinfo muhash` without a height argument against that node.

`gettxoutsetinfo muhash 72484` computes the UTXO set as of height 72,484, so you can compare even if your node has advanced further. If the block hash at height 72,484 differs, your node follows a different branch; if the block hash matches but the UTXO hash differs, there is a problem with the validation rules or data. These reference values were computed in this repository's operating environment; because the official node source is not public, they have not been checked against an official reference. Agreement between values computed independently by different people increases confidence.

## Trust boundaries and decentralized sync

- **What the local node verifies**: block hash PoW, `nBits`/ASERT difficulty, coinbase subsidy limits, BIP34/65/66/CSV/SegWit rules, scripts and signatures of every transaction (`defaultAssumeValid = 0`, so script verification is never skipped), and double spends against the UTXO set.
- **What still depends on an outside source**: block data and **which branch to follow** come by default from a single explorer, `blockchain.mobick.info`. The automatic reorg recovery in `sync_bmb_blocks.py` also calls `invalidateblock` based on explorer hashes. If the explorer stops, syncing new blocks stops, and if the explorer shows a different but valid branch, the node may follow it (blocks that violate consensus rules are still rejected by the local node).
- **P2P with other users' nodes**: bmbnet has no DNS seeds, so specify peers directly.

```bash
./build/bin/bitcoind -bmbnet -addnode=<peer IP or host>:8338
# or, on a running node:
./build/bin/bitcoin-cli -bmbnet addnode <peer IP>:8338 add
./build/bin/bitcoin-cli -bmbnet getpeerinfo
```

  Blocks received over P2P are validated with the same consensus rules. bmbnet's `nMinimumChainWork` is set to a conservative value (`0x6000000000000000`) below the chainwork at height 72,390, and is used to filter out low-work fake header chains.
- **Sharing block files or the cache**: after cleanly stopping a trusted user's node, copy its `blocks/` directory (`blk*.dat`, `rev*.dat`) and revalidate with `-reindex`, or copy the `sync_bmb_blocks_cache.sqlite` cache to inject blocks without API calls. In either case your own node revalidates the blocks; compare the result with the reference values above.

## Ledger analysis and running tests

### Ledger analysis

To look up any transaction, build the index with `txindex=1` (building the index on first start takes some time).

```bash
./build/bin/bitcoind -bmbnet -txindex=1 -daemon
./build/bin/bitcoin-cli -bmbnet getindexinfo
./build/bin/bitcoin-cli -bmbnet getrawtransaction <txid> true
```

Unspent outputs (UTXOs) of an address can be queried without an index using `scantxoutset`.

```bash
./build/bin/bitcoin-cli -bmbnet scantxoutset start '["addr(<address>)"]'
```

### Running tests

```bash
cmake --build build --target bitcoind test_bitcoin -j6
./build/bin/test_bitcoin --run_test='bmb*'
./build/bin/test_bitcoin --run_test='gncnet*'
./build/bin/test_bitcoin --run_test='pow_tests'

python3 test/functional/feature_height1_cb_exception_bmbnet.py --configfile=build/test/config.ini
python3 test/functional/feature_submitblock_pow_guard_bmbnet.py --configfile=build/test/config.ini
```

## bmbnet BIP activation heights and `nMinimumChainWork` (2026-12-28)

- On `bmbnet`, `BIP34Height`, `BIP66Height`, `BIP65Height`, and `CSVHeight` were changed from the Bitcoin mainnet values (227,931 / 363,725 / 388,381 / 419,328) to **1**. With the old values these four rules were not enforced up to the current height (about 72,000). `BIP34Hash` is set to the real height-1 block hash `00000000b90e2f31ce2cf3a9aa8a1f201d410ad4338ef9a5c34488d79efc6201` (used only to decide whether the BIP30 check can be skipped). SegWit was already active from height 1.
- `nMinimumChainWork` on `bmbnet` is set to `0x0000000000000000000000000000000000000000000000600000000000000000` (below the height 72,390 chainwork `0x63d7e3851d2e9f2594`). It does not affect `submitblock` injection.
- Verification: real blocks 1–72,484 were re-injected into an isolated `/tmp` node with 0 failures, and all block hashes for heights 0–72,484 and the UTXO hashes at height 72,484 matched the existing running node.
- **Limitation**: because the official Mobick node source is not public, consensus parameters such as BIP activation heights and minimum chain work were chosen from observation of the real chain data. They may differ from the official rules.

## Known limitations and next steps

- [x] bmbnet: implement the exact `aserti3-2d` ASERT and re-enable the `submitblock` `nBits`/DAA check (`fAllowSubmitBlockSkipPoW = false`). gncnet still keeps the provisional nBits skip.
- [x] bmbnet: enforce BIP34/65/66/CSV from height 1 and set a conservative `nMinimumChainWork`  
- [ ] Reduce dependence on the single explorer source (P2P sharing between user nodes, comparison across multiple sources)  
- [ ] Set up a light-client server such as Electrs for BMB
- [ ] Run `sync_bmb_blocks.py` periodically by polling for new blocks (continuous following)
- [ ] Release build + background/service operation
- [ ] Improve the quantum exposure report (category/address-level dashboard, etc.)

---

## License and disclaimer

Based on a fork of Bitcoin Core, and follows the original project's license (MIT, etc.).
The documentation and scripts in this repository are for **research, learning, and running your own node**.
The public BMB network rules may differ from this local fork's implementation, so verify consensus- and asset-related decisions yourself.

---

## Reference links

- Repository: https://github.com/choonsik-kim/bitcoin--bmb
- BMB API: https://blockchain.mobick.info
- Explorer: https://explorer.mobick.info
- Quantum exposure reference: https://wickedsmartbitcoin.com/quantum_exposure

=====================================
Bitcoin Core integration/staging tree
=====================================

https://bitcoincore.org

For an immediately usable, binary version of the Bitcoin Core software, see
https://bitcoincore.org/en/download/.

What is Bitcoin Core?
---------------------

Bitcoin Core connects to the Bitcoin peer-to-peer network to download and fully
validate blocks and transactions. It also includes a wallet and graphical user
interface, which can be optionally built.

Further information about Bitcoin Core is available in the [doc folder](/doc).

License
-------

Bitcoin Core is released under the terms of the MIT license. See [COPYING](COPYING) for more
information or see https://opensource.org/license/MIT.

Development Process
-------------------

The `master` branch is regularly built (see `doc/build-*.md` for instructions) and tested, but it is not guaranteed to be
completely stable. [Tags](https://github.com/bitcoin/bitcoin/tags) are created
regularly from release branches to indicate new official, stable release versions of Bitcoin Core.

The https://github.com/bitcoin-core/gui repository is used exclusively for the
development of the GUI. Its master branch is identical in all monotree
repositories. Release branches and tags do not exist, so please do not fork
that repository unless it is for development reasons.

The contribution workflow is described in [CONTRIBUTING.md](CONTRIBUTING.md)
and useful hints for developers can be found in [doc/developer-notes.md](doc/developer-notes.md).

Testing
-------

Testing and code review is the bottleneck for development; we get more pull
requests than we can review and test on short notice. Please be patient and help out by testing
other people's pull requests, and remember this is a security-critical project where any mistake might cost people
lots of money.

### Automated Testing

Developers are strongly encouraged to write [unit tests](src/test/README.md) for new code, and to
submit new unit tests for old code. Unit tests can be compiled and run
(assuming they weren't disabled during the generation of the build system) with: `ctest`. Further details on running
and extending unit tests can be found in [/src/test/README.md](/src/test/README.md).

There are also [regression and integration tests](/test), written
in Python.
These tests can be run (if the [test dependencies](/test) are installed) with: `build/test/functional/test_runner.py`
(assuming `build` is your build directory).

The CI (Continuous Integration) systems make sure that every pull request is tested on Windows, Linux, and macOS.
The CI must pass on all commits before merge to avoid unrelated CI failures on new pull requests.

### Manual Quality Assurance (QA) Testing

Changes should be tested by somebody other than the developer who wrote the
code. This is especially important for large or high-risk changes. It is useful
to add a test plan to the pull request description if testing the changes is
not straightforward.

Translations
------------

Changes to translations as well as new translations can be submitted to
[Bitcoin Core's Transifex page](https://explore.transifex.com/bitcoin/bitcoin/).

Translations are periodically pulled from Transifex and merged into the git repository. See the
[translation process](doc/translation_process.md) for details on how this works.

**Important**: We do not accept translation changes as GitHub pull requests because the next
pull from Transifex would automatically overwrite them again.
