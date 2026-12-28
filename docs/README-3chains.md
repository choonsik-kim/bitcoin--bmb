# BMB 3체인 운영 개요 (README-3chains)

## 머리말

- 목적: 이 트리에서 운영하는 세 체인(기본 비트코인 / `-bmbnet` / `-gncnet`)의 차이와 짧은 운영·테스트 방법을 정리한다.
- 최초 작성 기준 커밋: `f5c6eabb0c173be1b786d75ae042105caca85242` (2026-12-01, Asia/Seoul).
- 2026-12-28 갱신: bmbnet 1·2단계 합의 규칙 변경(`aserti3-2d` 정확 구현, 높이 1 코인베이스 상한, 높이 2 이상 3.125 BMB 반감 스케줄, bmbnet `fAllowSubmitBlockSkipPoW = false`)과 BIP34/65/66/CSV 활성화 높이 1, `nMinimumChainWork` 설정을 반영했다. 최신 상세는 [README.ko.md](../README.ko.md)를 따른다.
- 이 문서는 기존 저장소 `README.md`를 대체하지 않으며, `README.md`는 이 문서에 맞춰 bmbnet RPC 기본값(8337)과 submitblock PoW 생략 범위(결정 A)만 정정했다.
- 작성일: 2026-12-01 (Asia/Seoul).
- 주의: `chain-isolation-spec.md` 머리말의 대상 커밋(`3f2009802e`, 비교용 `6e9cf8a17a`)과 박스 스냅샷 `SNAPSHOT_HEAD.txt`(`3f2009802e…`)는 구버전이다. 이 문서의 "현재"는 위 bmb-lab 확인 커밋을 따른다.
- 브랜치 정책: feature 브랜치는 유지한다. push·병합은 춘식 승인 후에만 한다.

## 3체인 비교 표

| 항목 | 기본(플래그 없음) | `-bmbnet` | `-gncnet` |
|---|---|---|---|
| 합의 | 순수 비트코인 | 새 독립 체인 | 구체인(레거시 BTCMobick 복사) |
| 비트코인과 높이 공유 | 기본 체인 자체 | 없음 | 556,759까지 공유, 556,760부터 GNC 규칙 |
| 레거시 tip | — | — | 859,697 |
| `fBmbASERT` | false | true (높이 52501부터) | false |
| ASERT 상수 | — | 앵커 높이 52500, 앵커 nBits `0x1a01a53d`, half-life 172800초, 타깃 간격 600초 | — |
| `fBmbHeight1CoinbaseException` | false | true (높이 1 코인베이스를 19,687,503.125 BMB + 수수료로 제한) | false |
| 높이 1 코인베이스 | 면제 없음 | 상한 있음. 19,687,503.125 BMB + 수수료 초과 시 `bad-cb-amount` | 면제 없음. 50 초과 시 `bad-cb-amount` |
| `fAllowSubmitBlockSkipPoW` | false | false (`submitblock`에서도 `nBits`/DAA 검사) | true (임시, `bad-diffbits` 대조만 생략) |
| `fGncSubsidySchedule` / `nGncForkHeight` | false | false | true / 556760 |
| RPC 포트(이 트리 값) | main 8332, testnet3 18332, testnet4 48332, signet 38332, regtest 18443 | 8337 | 18537 |
| P2P 포트(이 트리 값) | main 8333, testnet3 18333, testnet4 48333, signet 38333, regtest 18444 | 8338 | 18538 |
| onion 수신 포트 | Core 기본(P2P+1) | 8339 (Core 기본 P2P+1, 스펙 미기재, 런타임 미검증) | 18539 (Core 기본 P2P+1, 스펙 미기재, 런타임 미검증) |
| 매직 `pchMessageStart`(이 트리 값) | main `f9beb4d9` (비트코인 공식 값) | `1e0b1e0b` | `fb4d4b4f` (소스 주석: locally assigned, official unverified) |
| 공식 매직·공식 포트 | 기본 체인은 비트코인 공식 값 | 공식 여부는 미확정 | 공식 여부는 미확정 |
| submitblock nBits 대조(`bad-diffbits`) 생략 | 없음(해시·nBits 모두 검사) | 없음(해시·nBits 모두 검사) | 있음. 해시 PoW(`high-hash`)는 항상 검사 |
| 보조금 규칙 | 비트코인 반감기(regtest interval 150) | `fBmbSubsidySchedule`: 3.125 BMB에서 시작해 210,000블록마다 반감 (높이 1 코인베이스는 별도 상한) | GNC 보조금표(아래) |

GNC 보조금표(`fGncSubsidySchedule=true`, 단위 BMB/BTC는 같은 sat):

| 높이 구간 | 보조금 | 비고 |
|---|---|---|
| < 556760 | 비트코인 반감기 (556759 = 12.5) | 공유 구간 |
| 556760–560999 | 2000 | 발행량 표 |
| 561000–629999 | 12.5 | 표 |
| 630000–672677 | 6.25 | 표 |
| 672678–673176 | 20000 | 예외 499블록 |
| 673177–791000 | 6.25 | 표 종료 |
| 791001–839999 | 6.25 | 사용자 지정, 표 밖 |
| 840000–1049999 | 3.125 | 사용자 지정, 표 밖. 팁 859697 = 3.125 |
| ≥ 1050000 | 미확정 | `ConnectBlock`이 `gnc-subsidy-undetermined`로 거절. `GetBlockSubsidy`의 `CAmount` 반환값만으로 성공/실패를 가리지 말 것. 1.5625·3.125 유지·0을 이 높이의 유효 보조금으로 보지 말 것 |

참고:

- `0x1a01a53d`는 ASERT 앵커 입력이며 높이 52501의 출력 nBits가 아니다. 52501의 정확 nBits는 52499·52500 시각에 의존하므로, 소스 상수만으로 한 숫자를 정하지 않는다.
- gncnet 포크의 첫 독자 블록은 높이 556760, 해시 `000000000031e5a024208c82271d3cd38be831d7655fe46173d4f48040e7900b`, 부모(556759, 비트코인 10주년) 해시 `0000000000000000000df0afc4e31685f7ee206bf210972163bcaf5800748bf5`. 556760에서 nBits를 `0x1d00ffff`로 리셋하는 것을 `PermittedDifficultyTransition` 예외로 허용한다(M2). 556761 이후 nBits가 다시 바뀌는 규칙(포크 이후 DAA)은 미확정이다.
- gncnet 제네시스는 비트코인 메인넷과 동일하다고 기존 문서에 적혀 있다(해시 `000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f`). 이 작업에서 해시를 재계산하지는 않았다.
- `nPowTargetSpacing`은 현재 600초이다. 5초로 바꾸지 않으며, 짧은 구간의 평균 간격 관찰을 합의 목표로 단정하지 않는다.
- `assumevalid`는 세 체인 모두 비워 둔다(모든 스크립트 검증). `minchainwork`는 gncnet은 비워 두고, bmbnet은 높이 72,390 chainwork보다 낮은 보수적 값 `0x6000000000000000`을 쓴다.
- bmbnet의 BIP34/66/65/CSV 활성화 높이는 1이다(2026-12-28 변경, 이전에는 비트코인 메인넷 높이). gncnet은 비트코인 메인넷 높이를 유지한다.
- 포크 이전 UTXO 사용 금지는 보류이며, 기본은 막지 않는다(이번 범위에서 구현하지 않음).
- 익스플로러 `subsidy` 필드는 보조금 근거로 쓰지 않는다(556760대에서 실제 코인베이스 합과 불일치가 확인됨).
- bmbnet·기본 체인은 GNC 보조금표를 쓰지 않는다. 기본 체인은 interval 210000이면 높이 672678 보조금이 6.25이다(12.5가 아님). bmbnet은 3.125 BMB 스케줄이라 높이 672678 보조금은 0.390625 BMB이다.
- bmbnet 높이 2는 높이 1 면제가 적용되지 않는다(C4).

## 운영 절차 (짧게)

아래는 플래그·스펙으로 단정할 수 있는 범위만 적는다. 이 작업에서 `bitcoind`를 새로 실행하거나 기존 노드 상태를 확인하지는 않았다.

1. 체인 선택: 플래그 없음 = 비트코인 기본 체인, `-bmbnet` = 새 체인, `-gncnet` = 구체인. 일반적인 `bitcoind` / `bitcoin-cli` 플래그 수준만 다룬다.
2. 데이터 디렉터리는 체인마다 분리한다. 실행 중인 bmbnet 노드와 그 데이터 디렉터리는 건드리지 않는다.
3. bmbnet은 `submitblock`에서도 `nBits`/DAA를 검사하므로 결정 A의 잔여 위험은 gncnet에만 남아 있다. gncnet 로컬 재구성 노드는 외부 연결 없이 운영할 것을 권장한다(`-listen=0 -connect=0`). 이는 운영 권고이며 합의 가드가 아니다. RPC는 로컬로 제한한다.
4. 문서나 conf 예시에 지갑·개인키·RPC 비밀번호를 넣지 않는다.
5. 레거시 블록 재구성(높이 0–556,759 가져오기, `--submit`)은 **미착수·승인 전**이다. 절차는 이 문서에서 단정하지 않는다.
6. push·병합은 춘식 승인 후에만 한다.

## 테스트 방법

빌드는 CMake만 사용한다(autotools 없음). 기존 빌드 디렉터리(`build`, `build-gncnet`)는 재설정하지 않는다. 새 예시 디렉터리 이름: `build-isolation`.

아래 명령은 내부 작업 문서와 스펙 §13.4에 문서화된 것이며, 이 작업에서 실행·통과를 확인하지 않았다(**미검증**). `BUILD_TESTS`가 꺼져 있으면 `test_bitcoin`이 없다.

```bash
cd /mnt/hdd/bitcoin--bmb
# 필요 시(이미 트리가 있으면 재실행하지 말 것). 예:
cmake -B build-isolation
# 필요 시: cmake -B build-isolation -DENABLE_IPC=OFF
cmake --build build-isolation --target test_bitcoin
```

유닛 5개 묶음:

```bash
build-isolation/bin/test_bitcoin --run_test=gncnet_subsidy_tests
build-isolation/bin/test_bitcoin --run_test=bmb_isolation_tests
build-isolation/bin/test_bitcoin --run_test=bmb_submitblock_pow_tests
build-isolation/bin/test_bitcoin --run_test=validation_tests
build-isolation/bin/test_bitcoin --run_test=pow_tests
```

기능 테스트 7개:

```bash
build-isolation/test/functional/test_runner.py \
  feature_submitblock_pow_guard \
  feature_submitblock_pow_guard_gncnet \
  feature_submitblock_pow_guard_bmbnet \
  feature_height1_cb_exception \
  feature_height1_cb_exception_bmbnet \
  feature_height1_cb_exception_gncnet \
  feature_prefork_utxo_spend_default
```

등록 요건:

- 유닛 소스: `src/test/CMakeLists.txt`의 `add_executable(test_bitcoin ...)`에 `gncnet_subsidy_tests.cpp`, `bmb_isolation_tests.cpp`, `bmb_submitblock_pow_tests.cpp`를 넣는다. `bmb_test_chains.h`는 소스 목록에 넣지 않는다.
- `test/functional/test_runner.py`의 `BASE_SCRIPTS`에 위 기능 테스트 7개 스크립트를 추가한다(기존 항목을 지우지 말 것).
- `NON_SCRIPTS`에 `bmb_powutil.py`와 `bmb_print_nonce_targets.py`를 추가한다(`BASE_SCRIPTS`에 넣지 말 것). 넣지 않으면 `test_runner`가 `WARNING! scripts not being run`으로 즉시 실패한다(`fail_on_warn`).

고정 nonce의 의미:

- bmbnet/gncnet 높이 1–2의 요구 nBits는 powLimit `0x1d00ffff`이라 파이썬 `solve()`가 비현실적이다(약 2^32 해시; 실측 약 2.9×10^5 h/s이면 약 4.1시간). C1/C3/C4는 결정적 헤더와 `FIXED_NONCES`만 사용한다(`solve` 폴백 없음). 상수가 `None`이면 `SkipTest`가 아니라 실패다.
- `CASE_NTIME_OFFSET`: `nTime = genesis_mediantime + offset`. C1=4, C3=1, C4=5(C4는 C1의 `nTime+1`). 상수 위치: `test/functional/bmb_powutil.py`.
- 고정 nonce 탐색 도우미: `PYTHONPATH=<bitcoin>/test/functional python3 test/functional/bmb_print_nonce_targets.py --genesis-hash <64-hex> --genesis-time <unix> [--c1-nonce <n>]`. 제네시스 해시/시각은 헬퍼에 하드코딩하지 않는다. C4에는 `--c1-nonce`가 필요하다.
- C2(regtest)는 요구 nBits `0x207fffff`로 `solve()`한다. 여기에 `0x1d00ffff`를 쓰면 `bad-diffbits`가 먼저 난다.
- 미채굴 `0x1A01A53D`로 기능 테스트 통과를 기대하지 않는다.
- `feature_prefork_utxo_spend_default.py`는 픽스처가 없으면 skip이 정상이다. skip은 통과가 아니다. 환경변수 값은 문서에 적지 않는다.

## 알려진 한계 / 미확정

- bmbnet·gncnet의 공식 매직·공식 포트: 미확정(스펙 §9). 위 표의 값은 이 트리에서 사용하는 값이다.
- onion 포트(bmbnet 8339, gncnet 18539): Bitcoin Core 기본(P2P+1)에 따른 값. 격리 스펙에는 없고, 이번 작업에서 런타임 바인딩을 관찰하지 않음(미검증). 공식 여부도 미확정.
- 포크 이후 DAA, 목표 블록 간격, 전 구간 MTP/미래 시간 제한: 미확정.
- 높이 1,050,000 이후 추가 반감: 미확정.
- 791001 이후·팁 859697 보조금의 온체인 코인베이스 출력 합 대조: 미실시(픽스처에 팁 본문 없음).
- Taproot 등 포크 이후 BIP 활성화 높이: 미확인.
- 포크 이전 UTXO 사용 금지: 보류, 기본은 막지 않음.
- `assumevalid`: 비움. `minchainwork`: gncnet 비움, bmbnet 보수적 값 설정.
- submitblock 결정 A 잔여 위험: gncnet에만 해당한다. 주장 nBits만 쉽게 잡고 그 타깃을 충족하는 유효 해시를 만든 블록이, gncnet 로컬 RPC `submitblock`으로 수용될 수 있다. gncnet은 외부 연결 없이 운영할 것을 권장한다. bmbnet은 `fAllowSubmitBlockSkipPoW = false`로 `submitblock`에서도 `nBits`/DAA를 검사한다. P2P 경로와 `ProcessNewBlock` 기본 인자는 바꾸지 않으므로 P2P는 계속 검사한다.
- 이 문서의 빌드·테스트 명령은 문서화만 했고, 이번 작업에서 실행·통과를 확인하지 않았다(미검증).
- 레거시 블록 재구성(0–556,759 가져오기, `--submit`): 미착수·승인 전. 절차를 단정하지 않는다.
- 기존 저장소 `README.md`는 이 문서에 맞춰 bmbnet RPC 기본값(8337)과 submitblock PoW 생략 범위(결정 A)를 정정했다. 과거 `check_pow` 기록 표 등 일부 구서술은 남아 있을 수 있다.
- 스펙 머리말의 HEAD 커밋은 현재와 불일치한다(구버전).
- 내부 작업 문서 스냅샷에는 최상위 README가 포함되지 않았다. 기존 README 구조는 이 저장소의 `README.md`를 읽기 전용으로 참고했다.
