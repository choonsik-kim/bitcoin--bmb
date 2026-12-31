# Bitcoin Core – BMB (BTCMobick) Hardfork

**언어:** [English](./README.md) | 한국어

Bitcoin Core를 포크하여 **BMB(BTCMobick) 공개 네트워크**를 로컬에서 풀 노드로 운영하기 위한 프로젝트입니다.  
`-bmbnet` 매개변수로 독립 체인 노드를 실행합니다.

- 저장소: [https://github.com/choonsik-kim/bitcoin--bmb](https://github.com/choonsik-kim/bitcoin--bmb)
- 참조 익스플로러 / API: [https://blockchain.mobick.info](https://blockchain.mobick.info), [https://explorer.mobick.info](https://explorer.mobick.info)
- 3체인 운영 개요: [docs/README-3chains.md](docs/README-3chains.md)

---

## 목표

1. Bitcoin Core에 **BMBNET** 체인 타입 추가
2. 제네시스·합의 파라미터를 BMB 공개 네트워크와 맞춤
3. Esplora API에서 블록을 가져와 `submitblock`으로 동기화
4. 높이 1 특별 발행, 52,501 이후 난이도 전환 등 합의 이슈를 처리해 **전체 동기화** 달성

---

## 네트워크 파라미터 (요약)

| 항목 | 값 |
|------|-----|
| 체인 인자 | `-bmbnet` |
| 매직 바이트 | `0x1e0b1e0b` |
| P2P 포트 | `8338` |
| 주소 / 서명 | 비트코인 메인넷과 동일 (P2PKH ver=0, P2SH ver=5, HRP `bc`) |
| 제네시스 해시 | `000000002f614682...` (공개 네트워크와 일치) |

데이터 디렉터리 예:

```text
Windows: %APPDATA%\Bitcoin\bmbnet\
Linux:   ~/.bitcoin/bmbnet/
```

---

## 주요 수정 파일

| 파일 | 내용 |
|------|------|
| `src/util/chaintype.h` / `.cpp` | `BMBNET` 열거형 및 문자열 매핑 |
| `src/chainparamsbase.cpp` | `-bmbnet` 매개변수 등록 |
| `src/kernel/chainparams.cpp` / `.h` | `CBMBParams` (제네시스, 매직, 포트, BIP34/65/66/CSV 활성화 높이 1, `nMinimumChainWork` 등) |
| `src/validation.cpp` / `.h` | 높이 1 코인베이스 상한(19,687,503.125 BMB + 수수료), bmbnet 3.125 BMB 반감 보조금, `check_pow` 전파 |
| `src/rpc/mining.cpp` | `submitblock` 경로의 `check_pow`를 `fAllowSubmitBlockSkipPoW`에 따라 결정 (bmbnet은 `false`이므로 `nBits`/DAA 검사) |
| `src/pow.cpp` | 높이 52,501부터 bmbnet에 Bitcoin ABC `aserti3-2d` ASERT 정확 구현 |

---

## 빌드 (Windows 예시)

요구 사항: Visual Studio 2026(또는 호환 C++ 워크로드), CMake.

의존성: Windows 빌드는 `vcpkg`로 의존성을 받습니다. Visual Studio의 "C++를 사용한 데스크톱 개발" 워크로드와 함께 vcpkg를 준비하고, `VCPKG_ROOT` 환경 변수를 vcpkg 폴더로 지정하세요(자세한 내용은 [doc/build-windows.md](doc/build-windows.md)). 동기화 스크립트용 Python에는 `pip install -r requirements.txt`로 `aiohttp`를 설치합니다.

```powershell
# 프로젝트 루트에서 (preset 이름은 환경에 맞게)
cmake --preset vs2026
cmake --build build --config Debug
# 운영용
cmake --build build --config Release
```

실행 파일 예:

```text
.\build\bin\Debug\bitcoind.exe
.\build\bin\Debug\bitcoin-cli.exe
```

---

## 노드 실행

```powershell
.\build\bin\Debug\bitcoind.exe -bmbnet
```

상태 확인:

```powershell
.\build\bin\Debug\bitcoin-cli.exe -bmbnet getblockchaininfo
```

**참고:** 개발·동기화 검증 단계에서는 Debug 빌드로도 충분합니다.  
장시간 상시 운영 시에는 Release 빌드를 권장합니다 (속도·메모리).

---

## 블록 동기화 (`sync_bmb_blocks.py`)

[Esplora API](https://blockchain.mobick.info)에서 블록 hex를 받아 로컬 노드에 `submitblock`으로 주입합니다.

### 특징

- `aiohttp` 세션 재사용, 동시성 제어 (`--concurrency`)
- SQLite 캐시 (`sync_bmb_blocks_cache.sqlite`)로 재실행 시 API 호출 최소화
- **시작 높이 자동 결정** (`--start-height` 생략 시)
  1. 로컬 노드 `getblockcount` + 1
  2. 실패 시 캐시 DB 최대 height + 1
  3. 둘 다 없으면 1부터
- 대용량 블록은 `bitcoin-cli -stdin submitblock` 사용 (명령줄 길이 제한 회피)
- **자동 재구성(reorg) 복구**: 시작 전에 로컬 tip 해시와 익스플로러의 같은 높이 해시를 비교하고, 다르면 최대 `--max-reorg-depth`(기본 50)블록 뒤로 공통 조상을 찾아 고아 블록을 `invalidateblock`으로 무효화하고 캐시 DB의 해당 구간을 지운 뒤 정식 체인을 다시 받습니다. tip 해시 조회가 실패하거나 범위 안에서 공통 조상을 찾지 못하면 체인을 바꾸지 않고 **종료 코드 3**으로 중단합니다.
- **블록 해시 1차 검증**: 익스플로러(또는 캐시)에서 받은 블록 hex의 80바이트 헤더를 double-SHA256 해서 익스플로러가 알려 준 블록 해시와 다르면 제출하지 않고 실패로 기록합니다.
- 메모리 절감: 처리 범위를 `--chunk-size`(기본 1000)블록 단위로 나눠 미리 받습니다.
- 종료 코드: `0` 성공, `1` 익스플로러 tip 조회 실패, `2` 일부 블록 제출 실패, `3` 재구성 검사/복구 실패로 안전 중단, `130` 사용자 중단
- 노드 경로 옵션: `--datadir`, `--rpcport`, `--conf`를 주면 `bitcoin-cli`에 해당 옵션만 전달합니다(지정하지 않으면 기존과 동일하게 기본 경로·conf 사용).

### 사용 예

```powershell
# 로컬 tip 다음부터 자동 이어받기 (권장)
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --concurrency 5

# 수동 시작 높이
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --start-height 68278 --concurrency 5
```

캐시 파일이 커져도(수백 MB) 정상입니다. 이미 받아 둔 높이의 hex는 API를 다시 치지 않습니다.

---

## Linux (Ubuntu) 빌드 및 동기화

Ubuntu 26.04에서 확인한 절차입니다. Windows 예시의 `build\bin\Debug\*.exe`와 달리, Linux 실행 파일은 `build/bin/`에 생성됩니다.

### 의존성

```bash
sudo apt install cmake pkgconf libevent-dev libboost-dev libsqlite3-dev
```

기본 CMake는 `ENABLE_IPC=ON`이라 Cap'n Proto가 필요합니다. IPC(멀티프로세스)를 쓰려면 `sudo apt install capnproto libcapnp-dev`를 추가하세요. IPC가 필요 없으면 구성 시 `-DENABLE_IPC=OFF`로 끌 수 있습니다. 이 환경의 성공 빌드는 Cap'n Proto를 설치한 뒤 기본값(`ENABLE_IPC=ON`)으로 진행했습니다.

### 빌드

```bash
cmake -B build
# IPC를 쓰지 않을 때: cmake -B build -DENABLE_IPC=OFF
cmake --build build -j8
```

실행 파일: `build/bin/bitcoind`, `build/bin/bitcoin-cli`

### 데이터 디렉터리

기본 경로는 `~/.bitcoin`이고, bmbnet은 그 아래 `bmbnet/` 하위 폴더를 사용합니다. `-datadir` 없이 실행하는 체인들은 이 기본 경로를 공유합니다.

데이터를 다른 디스크에 두려면 심볼릭 링크가 단순합니다. 데이터를 기본 경로가 아닌 곳에 두면 스크립트에 `--datadir`(필요하면 `--rpcport`, `--conf`)를 주면 되고, 심볼릭 링크를 쓰면 추가 옵션 없이 실행할 수 있습니다.

```bash
# 예: HDD에 데이터를 두고 기본 경로로 연결
mkdir -p /mnt/hdd/bmb-data
ln -s /mnt/hdd/bmb-data ~/.bitcoin
```

`bitcoind -bmbnet -datadir=/mnt/hdd/bmb-data`를 쓸 수도 있습니다. 이 경우 `bitcoin-cli`에도 같은 `-datadir`가 필요합니다.

### 노드 실행

이 포크의 기본값에서는 bmbnet P2P 포트는 8338, RPC 포트는 8337입니다. **P2P 8338은 온체인 기본 포트이므로 그대로 두고**, RPC 기본은 8337입니다. 데이터 디렉터리의 `bitcoin.conf`에서 RPC를 명시할 수도 있습니다. (`~/.bitcoin` 심볼릭 링크를 쓴 경우 실제 파일은 예를 들어 `/mnt/hdd/bmb-data/bitcoin.conf`입니다.)

```conf
[bmbnet]
rpcport=8337
```

`bitcoin-cli -bmbnet`과 `sync_bmb_blocks.py`는 포트를 하드코딩하지 않고 같은 conf를 읽으므로 추가 인자가 필요 없습니다. `-listen=0`은 더 이상 필요 없습니다.

```bash
./build/bin/bitcoind -bmbnet -daemon
./build/bin/bitcoin-cli -bmbnet getblockchaininfo
```

기대한 리스닝 상태: P2P는 `0.0.0.0:8338`(및 `[::]:8338`), RPC는 `127.0.0.1:8337`과 `[::1]:8337`. (온이온 기본 바인딩으로 `127.0.0.1:8339`가 열릴 수 있습니다.)

`quantum_scan.py`를 `--rpc-url`로 실행할 때는 이 conf를 쓰는 환경에서 `http://127.0.0.1:8337/`를 사용하세요. P2P 포트 8338로 두면 연결되지 않습니다.

### 동기화 스크립트

Ubuntu는 시스템 Python에 `pip` 설치를 막는 경우가 많습니다. 가상환경을 사용하세요.

```bash
python3 -m venv ~/ds
source ~/ds/bin/activate
pip install -r requirements.txt   # aiohttp>=3.8,<4
```

`sync_bmb_blocks_cache.sqlite`는 노드 데이터 폴더가 아니라, 블록 hex를 담은 SQLite 캐시입니다. 다른 컴퓨터에서 이미 받아 둔 파일을 복사해 재사용할 수 있습니다. 다만 캐시만으로는 노드의 chainstate가 채워지지 않습니다.

시작 높이 (`--start-height` 생략 시):

1. 로컬 노드 `getblockcount` + 1
2. 노드 조회 실패 시 캐시 DB 최대 높이 + 1
3. 둘 다 없으면 1부터

새 노드(높이 0)에서는 캐시가 가득 있어도 **1부터** 시작합니다. 캐시 끝 높이부터 건너뛰면 부모 블록이 없어 `submitblock`이 실패합니다.

`--cache-db`의 기본값은 현재 작업 디렉터리의 `sync_bmb_blocks_cache.sqlite`이므로, 경로를 명시하는 것을 권장합니다.

```bash
~/ds/bin/python sync_bmb_blocks.py \
  --bitcoin-cli ./build/bin/bitcoin-cli \
  --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
  --concurrency 5
# 기본 경로가 아닌 데이터 디렉터리·RPC 포트를 쓸 때
#   --datadir /mnt/hdd/bmb-data --rpcport 8337
```

백그라운드 실행 예:

```bash
# systemd --user (로그아웃하면 내려갈 수 있음)
systemd-run --user --unit=bmb-sync \
  --property=StandardOutput=append:/mnt/hdd/bmb-data/sync.log \
  --property=StandardError=append:/mnt/hdd/bmb-data/sync.log \
  ~/ds/bin/python /path/to/bitcoin--bmb/sync_bmb_blocks.py \
    --bitcoin-cli /path/to/bitcoin--bmb/build/bin/bitcoin-cli \
    --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
    --concurrency 5

# 또는
nohup ~/ds/bin/python sync_bmb_blocks.py \
  --bitcoin-cli ./build/bin/bitcoin-cli \
  --cache-db /mnt/hdd/bmb-data/sync_bmb_blocks_cache.sqlite \
  --concurrency 5 >> /mnt/hdd/bmb-data/sync.log 2>&1 &
```

진행 확인 / 중지:

```bash
tail -f /mnt/hdd/bmb-data/sync.log
./build/bin/bitcoin-cli -bmbnet getblockcount
systemctl --user status bmb-sync   # systemd로 띄운 경우
systemctl --user stop bmb-sync
./build/bin/bitcoin-cli -bmbnet stop
```

Ubuntu에서 확인한 예 (2026-12-01): 이전 작업용 캐시(높이 1–68,334, 1,646–5,000 구간에 553개 공백은 API로 보완)를 사용해 높이 68,706까지 일괄 동기화를 완료했습니다. 체인 데이터 약 395MB, `initialblockdownload: false`. tip은 그 이후 더 늘어날 수 있습니다.

### macOS 빌드

Homebrew와 CMake를 사용합니다 (자세한 내용은 [doc/build-osx.md](doc/build-osx.md)).

```bash
brew install cmake boost pkgconf libevent sqlite capnp
cmake -B build -DENABLE_IPC=OFF   # IPC가 필요 없으면
cmake --build build -j$(sysctl -n hw.ncpu)
python3 -m venv ~/ds && ~/ds/bin/pip install -r requirements.txt
./build/bin/bitcoind -bmbnet -daemon
```

macOS 기본 데이터 디렉터리는 `~/Library/Application Support/Bitcoin/bmbnet/`입니다. macOS 빌드는 아직 이 저장소에서 직접 검증하지 않았습니다.

### Windows와 Linux 경로 차이

| 항목 | Windows | Linux |
|------|---------|-------|
| 바이너리 | `.\build\bin\Debug\bitcoind.exe` (또는 Release) | `./build/bin/bitcoind` |
| 기본 데이터 디렉터리 | `%APPDATA%\Bitcoin\bmbnet\` | `~/.bitcoin/bmbnet/` |
| 스크립트 | `python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe` | venv의 `python`, `--bitcoin-cli ./build/bin/bitcoin-cli` |

---


## Linux (구체인 / 레거시 BTCMobick 복사 체인)

비트코인 메인넷 원장에서 갈라진 **레거시 BTCMobick(구체인)** 을 로컬에서 재구성하기 위한 체인 타입입니다.  
익스플로러: [https://explorer.mobick.info:444](https://explorer.mobick.info:444) (btc-rpc-explorer, 멤풀 없음).

뉴베드포드 공개망(`-bmbnet`)과는 별개입니다. 이 체인 타입은 로컬 복사·연구용이며, 시드가 비어 있어 공개 P2P에 자동 접속하지 않습니다.

### 확인된 사실 (2026-12-01, explorer.mobick.info:444)

- 제네시스 해시: `000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f` (비트코인 메인넷과 동일)
- 제네시스 헤더: `nVersion=1`, merkle `4a5e1e4baab89f3a...`, `nTime=1231006505`, `nBits=0x1d00ffff`, `nNonce=2083236893`. 헤더 double-SHA256으로 위 해시를 직접 재계산해 일치함을 확인했습니다.
- 높이 1 해시 `00000000839a8e6886ab5951d76f411475428afc90947ee320161bbf18eb6048` 도 비트코인 블록 1과 동일합니다.
- 높이 556,759 해시 `0000000000000000000df0afc4e31685f7ee206bf210972163bcaf5800748bf5` 는 비트코인 10주년 블록과 동일합니다. 여기까지는 비트코인 원장을 공유합니다.
- **높이 556,760** 이 첫 독자 블록입니다. 해시 `000000000031e5a024208c82271d3cd38be831d7655fe46173d4f48040e7900b`, `nBits=0x1d00ffff`(난이도 1로 리셋), 트랜잭션 1개. 비트코인 556,760과 다릅니다.
- 익스플로러 tip (조회 시점): 높이 859,697, 해시 `0000000000000240cadf7b7617b1a253ebe0165e017d9b8b2ee39395775a859b`.
- 주소 형식: 제네시스 출금 주소가 `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa` 이므로 base58/bech32는 비트코인 메인넷과 같은 것으로 봅니다.

공개 자료(백서·미디어)도 2019-01-03, 높이 556,759에서의 하드포크로 설명합니다. 일부 글은 556,760 이전 UTXO를 입력으로 쓰는 것을 금지한다고 합니다(코드로 검증하지는 못함).

### 이 복사본에 배정한 값 (공식 값이 아님)

원 BTCMobick 소스의 **매직바이트·P2P/RPC 포트는 공개 자료에서 확인하지 못했습니다.** 확인된 기존 체인과 겹치지 않게 로컬 값을 배정했습니다.

| 항목 | 값 | 비고 |
|------|-----|------|
| 체인 이름 / 플래그 | `gncnet` / `-gncnet` | `-chain=gncnet` 와 동일 |
| 데이터 디렉터리 하위 폴더 | `gncnet/` | 예: `/mnt/hdd/gncnet-data/gncnet/` (`-datadir` 사용 시) |
| 매직바이트 `pchMessageStart` | `0xfb 0x4d 0x4b 0x4f` | 로컬 배정. 비트코인 `f9beb4d9`, bmbnet `1e0b1e0b` 등과 다름 |
| P2P 포트 | `18538` | 로컬 배정. 메인 8333, bmbnet 8338, 테스트넷 18333 등과 다름 |
| RPC 포트 | `18537` | P2P와 다르게 배정 (bmbnet 기본값처럼 충돌하지 않게) |
| 제네시스 해시 | `000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f` | 확인됨 |
| 시드 | 없음 (`vSeeds`/`vFixedSeeds` 비움) | 공개망에 잘못 붙지 않도록 |

기존 포트와의 비교:

| 체인 | P2P | RPC (기본) | 매직 |
|------|-----|------------|------|
| Bitcoin main | 8333 | 8332 | `f9beb4d9` |
| testnet3 | 18333 | 18332 | (testnet magic) |
| signet | 38333 | 38332 | (signet magic) |
| testnet4 | 48333 | 48332 | `1c163f28` |
| regtest | 18444 | 18443 | `fabfb5da` |
| bmbnet | 8338 | 코드 기본 8337 | `1e0b1e0b` |
| **gncnet** | **18538** | **18537** | **`fb4d4b4f`** |

원 네트워크가 8333 등 비트코인과 같은 포트를 쓴다면 같은 머신에서 비트코인 메인넷과 충돌하므로, 이 복사본은 의도적으로 다른 포트를 씁니다. 공식 매직/포트가 확인되면 코드를 맞출 수 있습니다.

### 실행 예 (bmbnet 노드와 별도 datadir·포트)

실행 중인 `-bmbnet` 노드(`/mnt/hdd/bmb-data`, RPC 8337)를 건드리지 마세요.

```bash
./build-gncnet/bin/bitcoind -gncnet -datadir=/mnt/hdd/gncnet-data -daemon
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data getblockchaininfo
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data getblockhash 0
./build-gncnet/bin/bitcoin-cli -gncnet -datadir=/mnt/hdd/gncnet-data stop
```

### 난이도 검증

이 저장소에서 gncnet의 `submitblock`은 헤더의 `nBits`가 `GetNextWorkRequired`와 같은지(`bad-diffbits`)만 생략하고, 블록 해시가 그 난이도 목표를 만족하는지는 항상 검사합니다(`high-hash`). 이 nBits 대조 생략은 이제 gncnet에만 적용됩니다. bmbnet은 `fAllowSubmitBlockSkipPoW = false`이므로 `submitblock`에서도 nBits 대조와 해시 PoW를 모두 검사하며, 기본 체인(플래그 없음)도 둘 다 검사합니다.

추가로, `GetNextWorkRequired`의 높이 52,501 이후 BMB ASERT 계산은 합의 플래그 `fBmbASERT`가 켜진 체인(현재는 bmbnet만)에만 적용됩니다. gncnet은 이 플래그가 꺼져 있어, 포크 이전 공유 구간에서는 비트코인 난이도 규칙을 계산합니다. 556,760의 난이도 리셋은 비트코인 DAA와 맞지 않으므로, **P2P로 받는 경로(`check_pow=true`)에서는 여전히 `bad-diffbits`가 날 수 있습니다.** 로컬 복사는 `submitblock`을 쓰면 되며, gncnet의 `submitblock`은 여전히 nBits 대조만 생략합니다.

### 미확인 · 동기화 시 주의

- **공식 매직바이트, 공식 P2P/RPC 포트**: 미확인. 공개되어 있지 않다는 판단에 따라 위 임의값(`fb4d4b4f`, 18538/18537)을 유지합니다.
- **nMinimumChainWork, 체크포인트**: 미확인(비워 둠).
- **556,760 이후 난이도 조정 알고리즘**: 미확인. 포크 직후 `nBits`가 `0x1d00ffff`로 리셋된 것만 확인했습니다.
- **Taproot 등 포크 이후 BIP 활성화 높이**: 미확인. 포크 이전 BIP(34/65/66/CSV/SegWit)는 공유 구간과 맞추기 위해 비트코인 메인넷 높이를 복사했습니다.
- **556,760 이전 UTXO 사용 금지** 규칙은 구현하지 않았습니다. 역사적 블록에 그런 지출이 없다면 동기화에는 지장이 없을 수 있으나, 새 트랜잭션 정책은 원 네트워크와 다를 수 있습니다.
- 타임스탬프·블록 크기/가중치·서명 해시 등 난이도 이외의 포크 이후 합의 차이도 공식 소스가 없어 미확인입니다.
- 구체인 전체 블록 재구성 스크립트는 별도 작업입니다.

---

## 동기화 과정에서 해결한 이슈

| 단계 | 문제 | 대응 |
|------|------|------|
| 제네시스 | scriptSig 길이·머클루트·해시 불일치 | JSON 기반 코인베이스 수동 구성 후 해시 검증 |
| 높이 1 | 공공재 목적 대량 발행 → `bad-cb-amount` | `ConnectBlock`에서 높이 1 코인베이스를 19,687,503.125 BMB + 수수료로 제한 (`GetBmbCoinbaseRewardLimit`) |
| 대용량 블록 | WinError 206 (명령줄 길이) | `submitblock`에 `-stdin` |
| 52,501+ | 매 블록 난이도 조정(ASERT) → `bad-diffbits` | `CalculateASERT`에 `aserti3-2d` 정확 구현, bmbnet `submitblock`의 `nBits`/DAA 검사 재활성화 (`fAllowSubmitBlockSkipPoW = false`) |
| 전체 동기화 | IBD 완료 | `initialblockdownload: false` 확인 |

**주의:** bmbnet의 `submitblock`은 이제 nBits 대조(`bad-diffbits`)와 해시 PoW(`high-hash`)를 모두 검사합니다. gncnet은 여전히 nBits 대조만 생략하고 해시 PoW는 항상 검사합니다. 기본 체인은 둘 다 검사합니다.  
자세한 내용은 [bmbnet 합의 규칙 변경 (1·2단계, 2026-12-27)](#bmbnet-합의-규칙-변경-12단계-2026-12-27)을 참고하세요.

---

## 양자 노출 스캔 (`quantum_scan.py`)

[Wicked Smart Bitcoin – Quantum Exposure](https://wickedsmartbitcoin.com/quantum_exposure) 류의 분석용 도구입니다.  
**이미 지출된 입력에서 공개키가 드러난 scriptPubKey**를 모은 뒤, `dumptxoutset` UTXO와 매칭하여 아직 남아 있는(노출된) 잔고를 집계합니다.

### 준비

```powershell
# 노드 실행 중 UTXO 스냅샷 (높이 예: 68000)
.\build\bin\Debug\bitcoin-cli.exe -bmbnet dumptxoutset %APPDATA%\Bitcoin\bmbnet\utxo_h68000.dat
```

### 실행 (HTTP RPC 권장)

```powershell
python quantum_scan.py `
  --dump %APPDATA%\Bitcoin\bmbnet\utxo_h68000.dat `
  --rpc-url http://127.0.0.1:8337/ `
  --cookie %APPDATA%\Bitcoin\bmbnet\.cookie `
  --concurrency 4
```

### 동작 요약

1. UTXO 덤프 파싱  
2. 체인 스캔 (`getblock` verbosity=3) – 중단 후 같은 명령으로 **이어서 재개**  
3. 매칭 리포트 → `quantum_out/summary.json`, `exposed_utxos.csv`, `exposed_addresses.csv`

### 대형 블록

일부 블록(예: 높이 4868, 약 700KB·출력 2만개 이상)은 `getblock … 3` JSON이 매우 큽니다.  
스크립트는 `size ≥ 200KB` 블록을 **단독 처리 + 타임아웃 1800초**로 처리합니다.  
가능하면 `--rpc-url` + `--cookie` 사용을 권장합니다.

---

## bmbnet 합의 규칙 변경 (1·2단계, 2026-12-27)

bmbnet의 임시 동기화 우회를 실제 합의 규칙으로 교체했습니다. 별도 언급이 없으면 이 변경은 bmbnet에만 적용되며, 비트코인 체인과 gncnet에는 영향이 없습니다.

### ASERT(`aserti3-2d`) 정확 구현

`src/pow.cpp`의 `CalculateASERT()`를 Bitcoin ABC 표준 `aserti3-2d` 정수 다항식 구현(부동소수점 미사용)으로 교체했습니다. 높이 52,501부터 bmbnet(`fBmbASERT`)은 높이 52,500을 앵커(`nBits=0x1a01a53d`, 목표 간격 600초, 반감기 172,800초 = 2일)로 하여 매 블록 `nBits`를 이 함수로 계산합니다.

실체인 대조 검증: 높이 1–52,500은 52,500/52,500, 높이 52,501–72,379는 19,879/19,879가 일치했고 **`nBits` 불일치는 0건**입니다.

### 높이 1 코인베이스 상한과 높이 2 이상 보조금

`src/validation.cpp` / `src/validation.h`에서 기존의 높이 1 무제한 예외를 상한으로 바꿨습니다. `GetBmbCoinbaseRewardLimit()`이 높이 1 코인베이스를 **19,687,503.125 BMB + 수수료**로 제한합니다(초과 시 `bad-cb-amount`).

높이 2 이상에서는 `fBmbSubsidySchedule = true`에 따라 `GetBlockSubsidy()`가 **`3.125 BMB >> (nHeight / 210000)`**를 반환하며, 210,000블록마다 반감합니다. 비트코인 체인과 gncnet은 이 플래그를 켜지 않습니다.

### bmbnet `submitblock` 난이도 검증

`src/kernel/chainparams.cpp`에서 bmbnet의 `fAllowSubmitBlockSkipPoW = false`로 전환했습니다. 따라서 `submitblock` 경로에서도 헤더 `nBits`가 `GetNextWorkRequired`와 같은지(`bad-diffbits`)와 해시 PoW(`high-hash`)를 모두 검사합니다. gncnet은 `fAllowSubmitBlockSkipPoW = true`(임시)를 유지합니다.

### 검증 요약

- `test_bitcoin`: `bmb*` 23건, `pow_tests` 20건 모두 통과
- bmbnet 기능 테스트 `feature_height1_cb_exception_bmbnet.py`, `feature_submitblock_pow_guard_bmbnet.py` 통과
- 격리된 임시 노드에서 블록 1–72,390을 `submitblock`으로 재주입해 실패 0건이었고, 높이 72,390에서 UTXO 집합 해시(`hash_serialized_3`, `muhash`)가 기존 실행 노드와 완전히 일치했습니다.

---

## 내 원장 검증 기준값 · 대조 방법

동기화를 마친 뒤 아래 기준값과 자기 노드의 결과를 비교하면, 익스플로러 화면이 아니라 **자기 노드가 직접 검증해 만든 원장**이 같은 상태인지 확인할 수 있습니다.

기준 높이 **72,484** (2026-12-28, `/tmp` 격리 노드에 블록 1–72,484를 `submitblock`으로 새로 재주입해 기존 실행 노드와 대조한 값):

| 항목 | 값 |
|------|-----|
| 높이 | `72484` |
| `bestblockhash` | `000000000000020bb2185ee2a4836ae6c4dfce3110ddebbb1b9ece20938691fd` |
| `chainwork` | `000000000000000000000000000000000000000000000063f404510e834a0867` |
| `hash_serialized_3` | `bcec15aa61477d28b29ded25cd3964ce147a6f0991c45f24c40ce81b8f722793` |
| `muhash` | `fa58a82e3c93913adb543c225260d3b517aa08e37da25291f8c9d3dd1a991736` |
| `total_amount` | `19914012.5` BMB |
| `txouts` | `473549` |

대조 명령:

특정 높이의 원장을 조회하려면 기본값으로 꺼져 있는 `coinstatsindex`를 켜야 합니다. 기존 노드를 종료하고, 사용 중이던 실행 옵션을 그대로 유지한 채 `-coinstatsindex=1`을 추가해 다시 시작하세요. 또는 `bitcoin.conf`의 `[bmbnet]` 항목에 `coinstatsindex=1`을 추가한 뒤 기존 옵션으로 다시 시작할 수 있습니다. 이 기능을 쓰려면 bmbnet 1번 블록의 초기 배분을 인덱스에 반영하는 수정이 포함된 버전이 필요합니다.

```bash
./build/bin/bitcoin-cli -bmbnet getindexinfo coinstatsindex
```

`coinstatsindex`의 `best_block_height`가 72484 이상이면 다음 명령으로 비교하세요.

```bash
./build/bin/bitcoin-cli -bmbnet getblockhash 72484
./build/bin/bitcoin-cli -bmbnet getblockheader 000000000000020bb2185ee2a4836ae6c4dfce3110ddebbb1b9ece20938691fd
./build/bin/bitcoin-cli -bmbnet gettxoutsetinfo muhash 72484
```

`hash_serialized_3`는 특정 과거 높이로 조회할 수 없습니다. 인덱스 없이 비교하려면 별도의 새 노드를 만들고 `sync_bmb_blocks.py`에 `--start-height 1 --end-height 72484`를 지정해 동기화하세요. 해당 임시 노드의 높이가 정확히 72484인지 확인한 뒤, 그 노드에 `gettxoutsetinfo hash_serialized_3`와 `gettxoutsetinfo muhash`를 높이 인수 없이 실행합니다.

`gettxoutsetinfo muhash 72484`는 높이 72484 시점의 UTXO 집합을 계산하므로, 노드가 그 뒤로 더 진행했어도 비교할 수 있습니다. 높이 72,484의 블록 해시가 다르면 다른 분기를 따르고 있는 것이고, 블록 해시는 같은데 UTXO 해시가 다르면 검증 규칙이나 데이터에 문제가 있는 것입니다. 이 기준값은 이 저장소 운영 환경에서 계산한 값이며, 공식 노드 소스가 공개되지 않아 공식 기준값과 대조한 것은 아닙니다. 서로 다른 사람이 독립적으로 계산한 값이 일치할수록 신뢰도가 높아집니다.

## 신뢰 경계 · 탈중앙화 동기화

- **로컬 노드가 검증하는 것**: 블록 해시 PoW, `nBits`/ASERT 난이도, 코인베이스 보조금 상한, BIP34/65/66/CSV/SegWit 규칙, 모든 거래의 스크립트·서명(`defaultAssumeValid = 0`이라 서명 검증을 건너뛰지 않음), UTXO 이중지불 여부.
- **아직 외부에 의존하는 것**: 블록 데이터와 **어느 분기를 따를지**는 기본적으로 익스플로러 `blockchain.mobick.info` 한 곳에서 옵니다. `sync_bmb_blocks.py`의 자동 재구성 복구도 익스플로러 해시를 기준으로 `invalidateblock`을 호출합니다. 익스플로러가 멈추면 새 블록 동기화도 멈추고, 익스플로러가 유효하지만 다른 분기를 보여 주면 그 분기를 따라갈 수 있습니다(단, 합의 규칙에 어긋나는 블록은 로컬 노드가 거부합니다).
- **다른 사용자 노드와 P2P로 연결**: bmbnet은 DNS 시드가 없으므로 상대 노드를 직접 지정합니다.

```bash
./build/bin/bitcoind -bmbnet -addnode=<상대 노드 IP 또는 호스트>:8338
# 또는 실행 중인 노드에
./build/bin/bitcoin-cli -bmbnet addnode <상대 노드 IP>:8338 add
./build/bin/bitcoin-cli -bmbnet getpeerinfo
```

  P2P로 받은 블록도 같은 합의 규칙으로 검증됩니다. bmbnet의 `nMinimumChainWork`는 높이 72,390 시점 chainwork보다 낮은 보수적 값(`0x6000000000000000`)으로 설정되어 있어, 작업량이 적은 가짜 헤더 체인을 거르는 데 쓰입니다.
- **블록 파일·캐시 공유**: 신뢰하는 다른 사용자의 노드를 정상 종료한 뒤 `blocks/` 디렉터리(`blk*.dat`, `rev*.dat`)를 복사하고 `-reindex`로 다시 검증하게 하거나, `sync_bmb_blocks_cache.sqlite` 캐시를 복사해 API 호출 없이 주입할 수 있습니다. 어느 경우든 블록은 자기 노드가 다시 검증하며, 결과는 위 기준값과 대조하세요.

## 원장 분석 · 테스트 실행

### 원장 분석

모든 거래 조회를 하려면 `txindex=1`로 인덱스를 만듭니다(처음 켤 때 인덱스 구축에 시간이 걸립니다).

```bash
./build/bin/bitcoind -bmbnet -txindex=1 -daemon
./build/bin/bitcoin-cli -bmbnet getindexinfo
./build/bin/bitcoin-cli -bmbnet getrawtransaction <txid> true
```

특정 주소의 미사용 출력(UTXO)은 인덱스 없이 `scantxoutset`으로 조회할 수 있습니다.

```bash
./build/bin/bitcoin-cli -bmbnet scantxoutset start '["addr(<주소>)"]'
```

### 테스트 실행

```bash
cmake --build build --target bitcoind test_bitcoin -j6
./build/bin/test_bitcoin --run_test='bmb*'
./build/bin/test_bitcoin --run_test='gncnet*'
./build/bin/test_bitcoin --run_test='pow_tests'

python3 test/functional/feature_height1_cb_exception_bmbnet.py --configfile=build/test/config.ini
python3 test/functional/feature_submitblock_pow_guard_bmbnet.py --configfile=build/test/config.ini
```

## bmbnet BIP 활성화 높이와 `nMinimumChainWork` (2026-12-28)

- `bmbnet`의 `BIP34Height`, `BIP66Height`, `BIP65Height`, `CSVHeight`를 비트코인 메인넷 값(227,931 / 363,725 / 388,381 / 419,328)에서 **모두 1**로 바꿨습니다. 이전 값에서는 현재 높이(약 72,000)까지 이 네 규칙이 적용되지 않았습니다. `BIP34Hash`는 실제 높이 1 블록 해시 `00000000b90e2f31ce2cf3a9aa8a1f201d410ad4338ef9a5c34488d79efc6201`로 설정했습니다(BIP30 검사 생략 판단에만 사용). SegWit은 원래부터 높이 1입니다.
- `bmbnet`의 `nMinimumChainWork`를 `0x0000000000000000000000000000000000000000000000600000000000000000`으로 설정했습니다(높이 72,390 chainwork `0x63d7e3851d2e9f2594`보다 낮음). `submitblock` 주입에는 영향이 없습니다.
- 검증: `/tmp` 격리 노드에 실제 블록 1–72,484를 재주입해 실패 0건이었고, 0–72,484 전체 블록 해시와 높이 72,484 UTXO 해시가 기존 실행 노드와 일치했습니다.
- **한계**: 공식 모빅 노드 소스가 공개되지 않았으므로, BIP 활성화 높이와 최소 체인 작업량 같은 합의 파라미터는 실제 체인 데이터를 관찰해 정한 값입니다. 공식 규칙과 다를 가능성을 배제할 수 없습니다.

## 알려진 한계 · 다음 단계

- [x] bmbnet: `aserti3-2d` ASERT 정확 구현 및 `submitblock`의 `nBits`/DAA 검사 재활성화 (`fAllowSubmitBlockSkipPoW = false`). gncnet은 임시 nBits 생략을 유지  
- [x] bmbnet: BIP34/65/66/CSV를 높이 1부터 적용, `nMinimumChainWork` 보수적 기준값 설정  
- [ ] 익스플로러 단일 출처 의존 완화 (사용자 노드 간 P2P 공유, 복수 출처 대조)  
- [ ] Electrs 등 라이트 클라이언트용 서버를 BMB에 맞게 구성  
- [ ] 새 블록 폴링으로 `sync_bmb_blocks.py` 주기 실행 (상시 팔로잉)  
- [ ] Release 빌드 + 백그라운드/서비스 운영  
- [ ] 양자 노출 리포트 고도화 (카테고리·주소 단위 대시보드 등)

---

## 라이선스 · 면책

Bitcoin Core 포크 기반이며, 원 프로젝트 라이선스(MIT 등)를 따릅니다.  
이 저장소의 설명과 스크립트는 **연구·학습·자체 노드 운영** 목적입니다.  
공개 BMB 네트워크 규칙과 로컬 포크 구현이 다를 수 있으니, 합의·자산 관련 결정은 스스로 검증하세요.

---

## 참고 링크

- 저장소: https://github.com/choonsik-kim/bitcoin--bmb  
- BMB API: https://blockchain.mobick.info  
- 익스플로러: https://explorer.mobick.info  
- 양자 노출 참고: https://wickedsmartbitcoin.com/quantum_exposure  

=====================================
Bitcoin Core integration/staging tree
=====================================

https://bitcoincore.org

바로 사용할 수 있는 바이너리 버전의 Bitcoin Core 소프트웨어는
https://bitcoincore.org/en/download/ 를 참고하세요.

Bitcoin Core란?
---------------

Bitcoin Core는 Bitcoin P2P 네트워크에 연결해 블록과 트랜잭션을 내려받고 완전히
검증합니다. 선택적으로 빌드할 수 있는 지갑과 그래픽 사용자 인터페이스(GUI)도 포함합니다.

Bitcoin Core에 대한 자세한 정보는 [doc 폴더](/doc)에 있습니다.

라이선스
--------

Bitcoin Core는 MIT 라이선스 조건으로 배포됩니다. 자세한 내용은 [COPYING](COPYING) 또는
https://opensource.org/license/MIT 를 참고하세요.

개발 프로세스
-------------

`master` 브랜치는 정기적으로 빌드(`doc/build-*.md`의 지침 참고)되고 테스트되지만,
완전히 안정적이라는 보장은 없습니다. Bitcoin Core의 새로운 공식 안정 릴리스 버전을 나타내기 위해
릴리스 브랜치에서 정기적으로 [태그](https://github.com/bitcoin/bitcoin/tags)가 생성됩니다.

https://github.com/bitcoin-core/gui 저장소는 GUI 개발에만 사용됩니다. 이 저장소의 master 브랜치는
모든 monotree 저장소에서 동일합니다. 릴리스 브랜치와 태그가 없으므로, 개발 목적이 아니라면
그 저장소를 포크하지 마세요.

기여 워크플로는 [CONTRIBUTING.md](CONTRIBUTING.md)에 설명되어 있고,
개발자에게 유용한 힌트는 [doc/developer-notes.md](doc/developer-notes.md)에서 찾을 수 있습니다.

테스팅
------

테스팅과 코드 리뷰는 개발의 병목입니다. 짧은 시간 안에 리뷰하고 테스트할 수 있는 것보다 더 많은 풀
리퀘스트가 들어옵니다. 조금만 기다려 주시고 다른 사람의 풀 리퀘스트를 테스트하는 데 도움을 주세요.
또한 이 프로젝트는 어떤 실수든 사람들에게 큰 금전적 손실을 줄 수 있는 보안에 민감한 프로젝트라는 점을
기억해 주세요.

### 자동화 테스트

개발자는 새 코드에 대해 [단위 테스트](src/test/README.md)를 작성하고, 기존 코드에 대해서도
새 단위 테스트를 제출하도록 강력히 권장됩니다. 단위 테스트는 (빌드 시스템 생성 시 비활성화하지 않았다면)
`ctest`로 컴파일하고 실행할 수 있습니다. 단위 테스트 실행과 확장에 대한 자세한 내용은
[/src/test/README.md](/src/test/README.md)에서 확인할 수 있습니다.

Python으로 작성된 [회귀 및 통합 테스트](/test)도 있습니다.
이 테스트는 ([테스트 의존성](/test)이 설치되어 있다면) `build/test/functional/test_runner.py`로
실행할 수 있습니다(`build`가 빌드 디렉터리라고 가정).

CI(지속적 통합) 시스템은 모든 풀 리퀘스트가 Windows, Linux, macOS에서 테스트되도록 합니다.
새 풀 리퀘스트에서 관련 없는 CI 실패가 생기지 않도록, 병합 전에 모든 커밋에서 CI를 통과해야 합니다.

### 수동 품질 보증(QA) 테스트

변경 사항은 코드를 작성한 개발자가 아닌 다른 사람이 테스트해야 합니다.
크고 위험도가 높은 변경에서는 특히 중요합니다. 변경 사항 테스트가 간단하지 않다면
풀 리퀘스트 설명에 테스트 계획을 추가하는 것이 유용합니다.

번역
----

번역 변경과 새 번역은 [Bitcoin Core의 Transifex 페이지](https://explore.transifex.com/bitcoin/bitcoin/)로
제출할 수 있습니다.

번역은 주기적으로 Transifex에서 가져와 git 저장소에 병합됩니다. 이 과정의 자세한 내용은
[번역 프로세스](doc/translation_process.md)를 참고하세요.

**중요**: 다음 Transifex 가져오기 때 자동으로 다시 덮어써지므로, GitHub 풀 리퀘스트로는 번역 변경을 받지 않습니다.
