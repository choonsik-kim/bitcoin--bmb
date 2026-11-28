# Bitcoin Core – BMB (BTCMobick) Hardfork

Bitcoin Core를 포크하여 **BMB(BTCMobick) 공개 네트워크**를 로컬에서 풀 노드로 운영하기 위한 프로젝트입니다.  
`-bmbnet` 매개변수로 독립 체인 노드를 실행합니다.

- 저장소: [https://github.com/choonsik-kim/bitcoin--bmb](https://github.com/choonsik-kim/bitcoin--bmb)
- 참조 익스플로러 / API: [https://blockchain.mobick.info](https://blockchain.mobick.info), [https://explorer.mobick.info](https://explorer.mobick.info)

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

데이터 디렉터리 예 (Windows):

```text
%APPDATA%\Bitcoin\bmbnet\
```

---

## 주요 수정 파일

| 파일 | 내용 |
|------|------|
| `src/util/chaintype.h` / `.cpp` | `BMBNET` 열거형 및 문자열 매핑 |
| `src/chainparamsbase.cpp` | `-bmbnet` 매개변수 등록 |
| `src/kernel/chainparams.cpp` / `.h` | `CBMBParams` (제네시스, 매직, 포트 등) |
| `src/validation.cpp` / `.h` | 높이 1 코인베이스 예외, `check_pow` 전파 |
| `src/rpc/mining.cpp` | `submitblock` 경로에서 `check_pow=false` 전달 |
| `src/pow.cpp` | ASERT 시도 후, 동기화용 PoW 검증 우회로 대체 |

---

## 빌드 (Windows 예시)

요구 사항: Visual Studio 2026(또는 호환 C++ 워크로드), CMake.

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

### 사용 예

```powershell
# 로컬 tip 다음부터 자동 이어받기 (권장)
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --concurrency 5

# 수동 시작 높이
python sync_bmb_blocks.py --bitcoin-cli .\build\bin\Debug\bitcoin-cli.exe --start-height 68278 --concurrency 5
```

캐시 파일이 커져도(수백 MB) 정상입니다. 이미 받아 둔 높이의 hex는 API를 다시 치지 않습니다.

---

## 동기화 과정에서 해결한 이슈

| 단계 | 문제 | 대응 |
|------|------|------|
| 제네시스 | scriptSig 길이·머클루트·해시 불일치 | JSON 기반 코인베이스 수동 구성 후 해시 검증 |
| 높이 1 | 공공재 목적 대량 발행 → `bad-cb-amount` | `ConnectBlock`에 높이 1 예외 |
| 대용량 블록 | WinError 206 (명령줄 길이) | `submitblock`에 `-stdin` |
| 52,501+ | 매 블록 난이도 조정(ASERT 추정) → `bad-diffbits` | `submitblock` → `ProcessNewBlock` 경로에 `check_pow=false` 전파 |
| 전체 동기화 | IBD 완료 | `initialblockdownload: false` 확인 |

**주의:** 현재 동기화는 submit 경로에서 **난이도(PoW) 검증을 우회**한 결과입니다.  
BMB의 정확한 ASERT(또는 해당 알고리즘) 파라미터가 확정되면 정식 구현으로 교체하는 것이 좋습니다.

---

## 양자 노출 스캔 (`quantum_scan.py`)

[Wicked Smart Bitcoin – Quantum Exposure](https://wickedsmartbitcoin.com/quantum_exposure) 류의 분석용 도구입니다.  
**이미 지출된 입력에서 공개키가 드러난 scriptPubKey**를 모은 뒤, `dumptxoutset` UTXO와 매칭하여 아직 남아 있는(노출된) 잔고를 집계합니다.

### 준비

```powershell
# 노드 실행 중 UTXO 스냅샷 (높이 예: 68000)
.\build\bin\Debug\bitcoin-cli.exe -bmbnet dumptxoutset C:\Users\hello\AppData\Local\Bitcoin\bmbnet\utxo_h68000.dat
```

### 실행 (HTTP RPC 권장)

```powershell
python quantum_scan.py `
  --dump C:\Users\hello\AppData\Local\Bitcoin\bmbnet\utxo_h68000.dat `
  --rpc-url http://127.0.0.1:8338/ `
  --cookie C:\Users\hello\AppData\Local\Bitcoin\bmbnet\.cookie `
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

## 현재 상태 (대화 기준 스냅샷)

| 항목 | 내용 |
|------|------|
| 동기화 | 수만 블록대까지 진행 (예: 68k+), IBD 완료 이력 있음 |
| 데이터 크기 | 수백 MB 규모 (체인·캐시 포함) |
| PoW | submit 경로 우회 중 – 정식 ASERT 등 미구현 |
| 지갑 연결 | Electrum/BlueWallet 등은 BMB용 Electrs 등 별도 서버 필요 |

수치는 노드·시점에 따라 달라지므로 `getblockchaininfo`로 확인하세요.

---

## 알려진 한계 · 다음 단계

- [ ] BMB 난이도 조정(ASERT 등) 파라미터 확정 후 `pow` 정식 구현, `check_pow` 우회 제거  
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
