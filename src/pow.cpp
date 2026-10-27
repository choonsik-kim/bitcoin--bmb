// Copyright (c) 2009-2010 Satoshi Nakamoto
// Copyright (c) 2009-present The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <pow.h>

#include <arith_uint256.h>
#include <chain.h>
#include <primitives/block.h>
#include <uint256.h>
#include <util/check.h>

// BMB: ASERT(aserti32d) 난이도 조정 파라미터.
// BCH의 ASERT와 동일한 초기값을 사용하며, bad-diffbits 발생 시 이 값들을 조정한다.
// - BMB_ASERT_ANCHOR_HEIGHT: 앵커 블록 높이 (이 블록의 nBits를 기준으로 계산)
// - BMB_ASERT_ANCHOR_BITS: 앵커 블록의 nBits (고정값)
// - BMB_ASERT_HALF_LIFE: half-life (초). BCH 기본값은 2일(172800초).
static constexpr int BMB_ASERT_ANCHOR_HEIGHT = 52500;
static constexpr uint32_t BMB_ASERT_ANCHOR_BITS = 0x1a01a53d;
static constexpr int64_t BMB_ASERT_HALF_LIFE = 172800; // 2 days

// BMB: ASERT(aserti32d) 방식의 1블록 주기 난이도 계산.
// Bitcoin ABC의 aserti32d.cpp 구현을 참고하였다.
// next_target = anchor_target * 2^((time_delta - height_delta * spacing) / half_life)
// 여기서 time_delta = pindexLast->GetBlockTime() - anchor->GetBlockTime(),
//       height_delta = pindexLast->nHeight + 1 - anchor_height.
unsigned int GetNextBmbWorkRequired(const CBlockIndex* pindexLast, const Consensus::Params& params)
{
    if (params.fPowNoRetargeting)
        return pindexLast->nBits;

    const CBlockIndex* anchor = pindexLast->GetAncestor(BMB_ASERT_ANCHOR_HEIGHT);
    assert(anchor != nullptr);

    const int64_t nTargetSpacing = params.nPowTargetSpacing;
    const int64_t nHeightDelta = (int64_t)pindexLast->nHeight + 1 - BMB_ASERT_ANCHOR_HEIGHT;
    const int64_t nTimeDelta = pindexLast->GetBlockTime() - anchor->GetBlockTime();

    // exponent = (time_delta - height_delta * spacing) / half_life
    // 2^exponent 를 고정소수점(16비트 소수부)으로 계산한다.
    // ASERT는 클램프 없이 지수적으로 난이도를 조정한다.
    const int64_t nExponentNumerator = nTimeDelta - nHeightDelta * nTargetSpacing;

    // 2^(x) 계산: x = nExponentNumerator / BMB_ASERT_HALF_LIFE
    // 정밀도를 위해 2^16 스케일을 사용한다.
    constexpr int64_t SHIFT = 16;
    constexpr int64_t ONE = int64_t{1} << SHIFT;

    // exponent 를 SHIFT 스케일로 변환
    // nExponentNumerator * ONE / BMB_ASERT_HALF_LIFE
    // 오버플로 방지를 위해 부호를 분리하여 계산한다.
    int64_t nExponentScaled;
    if (nExponentNumerator >= 0) {
        nExponentScaled = (nExponentNumerator / BMB_ASERT_HALF_LIFE) * ONE
                        + ((nExponentNumerator % BMB_ASERT_HALF_LIFE) * ONE) / BMB_ASERT_HALF_LIFE;
    } else {
        const int64_t nAbs = -nExponentNumerator;
        nExponentScaled = -((nAbs / BMB_ASERT_HALF_LIFE) * ONE
                          + ((nAbs % BMB_ASERT_HALF_LIFE) * ONE) / BMB_ASERT_HALF_LIFE);
    }

    // 정수부와 소수부 분리
    int64_t nIntegerPart = nExponentScaled / ONE;
    int64_t nFractionPart = nExponentScaled % ONE;
    if (nFractionPart < 0) {
        nFractionPart += ONE;
        nIntegerPart -= 1;
    }

    // 2^fraction (fraction in [0, 1)) 를 테일러/이항 근사 없이
    // 반복 제곱으로 계산: 2^(fraction) = exp(fraction * ln2)
    // 여기서는 정밀도보다 안전성을 우선하여, 2^fraction 을
    // 1 + fraction*ln2 + ... 대신 이진 분해로 근사한다.
    // 간단하고 정확한 방법: 2^fraction ≈ (1 + fraction/2^16)^(2^16) 근사는 부정확하므로
    // 2^fraction 을 16비트 정밀도로 계산하기 위해 반복 곱셈을 사용한다.
    // fraction = nFractionPart / ONE
    // 2^fraction = product_{i=1..16} (1 + b_i * 2^-i) 의 근사 대신,
    // 정확도를 위해 2^(nFractionPart / ONE) 을 직접 계산한다.
    // 여기서는 2^x = e^(x ln2) 를 이용하되, 정수 지수부는 시프트로 처리한다.

    // 2^fraction 계산 (fraction in [0,1)): 이진 전개
    // 2^f = 1 + f*ln2 + (f*ln2)^2/2! + ...
    // 16비트 정밀도면 충분하므로, ln2 를 고정소수점으로 사용한다.
    // ln2 ≈ 0.6931471805599453
    // ONE 스케일에서 ln2_scaled = 0.6931471805599453 * 65536 ≈ 45426
    constexpr int64_t LN2_SCALED = 45426;

    // t = fraction * ln2 (ONE 스케일)
    // nFractionPart in [0, ONE), LN2_SCALED in ONE scale
    // t = nFractionPart * LN2_SCALED / ONE
    int64_t t = (nFractionPart * LN2_SCALED) / ONE;

    // e^t ≈ 1 + t + t^2/2 + t^3/6 + t^4/24 (t < ln2 < 1)
    // ONE 스케일 유지
    int64_t t2 = (t * t) / ONE;
    int64_t t3 = (t2 * t) / ONE;
    int64_t t4 = (t3 * t) / ONE;
    int64_t exp_t = ONE + t + t2 / 2 + t3 / 6 + t4 / 24;

    // 2^exponent = 2^nIntegerPart * 2^fraction
    // 2^fraction = exp_t (ONE 스케일)
    // 최종 target = anchor_target * 2^exponent
    const arith_uint256 bnPowLimit = UintToArith256(params.powLimit);
    arith_uint256 bnAnchorTarget;
    bnAnchorTarget.SetCompact(BMB_ASERT_ANCHOR_BITS);

    arith_uint256 bnNew = bnAnchorTarget;

    // 2^nIntegerPart 적용
    if (nIntegerPart >= 0) {
        // 오버플로 방지: powLimit 보다 커지면 powLimit 으로 클램프
        for (int64_t i = 0; i < nIntegerPart; ++i) {
            bnNew <<= 1;
            if (bnNew > bnPowLimit) {
                bnNew = bnPowLimit;
                break;
            }
        }
    } else {
        for (int64_t i = 0; i < -nIntegerPart; ++i) {
            bnNew >>= 1;
            if (bnNew == 0) break;
        }
    }

    // 2^fraction 적용 (exp_t / ONE 스케일)
    bnNew *= (uint64_t)exp_t;
    bnNew /= (uint64_t)ONE;

    if (bnNew > bnPowLimit)
        bnNew = bnPowLimit;
    if (bnNew == 0)
        bnNew = 1;

    return bnNew.GetCompact();
}

unsigned int GetNextWorkRequired(const CBlockIndex* pindexLast, const CBlockHeader *pblock, const Consensus::Params& params)
{
    assert(pindexLast != nullptr);
    unsigned int nProofOfWorkLimit = UintToArith256(params.powLimit).GetCompact();

    // BMB: 52,501 블록 이후에는 ASERT 방식으로 매 블록마다 난이도를 재계산한다.
    if (pindexLast->nHeight + 1 >= 52501) {
        return GetNextBmbWorkRequired(pindexLast, params);
    }

    // Only change once per difficulty adjustment interval
    if ((pindexLast->nHeight+1) % params.DifficultyAdjustmentInterval() != 0)
    {
        if (params.fPowAllowMinDifficultyBlocks)
        {
            // Special difficulty rule for testnet:
            // If the new block's timestamp is more than 2* 10 minutes
            // then it MUST be a min-difficulty block.
            if (pblock->GetBlockTime() > pindexLast->GetBlockTime() + params.nPowTargetSpacing*2)
                return nProofOfWorkLimit;
            else
            {
                // Return the last non-special-min-difficulty-rules-block
                const CBlockIndex* pindex = pindexLast;
                while (pindex->pprev && pindex->nHeight % params.DifficultyAdjustmentInterval() != 0 && pindex->nBits == nProofOfWorkLimit)
                    pindex = pindex->pprev;
                return pindex->nBits;
            }
        }
        return pindexLast->nBits;
    }

    // Go back by what we want to be 14 days worth of blocks
    int nHeightFirst = pindexLast->nHeight - (params.DifficultyAdjustmentInterval()-1);
    assert(nHeightFirst >= 0);
    const CBlockIndex* pindexFirst = pindexLast->GetAncestor(nHeightFirst);
    assert(pindexFirst);

    return CalculateNextWorkRequired(pindexLast, pindexFirst->GetBlockTime(), params);
}

unsigned int CalculateNextWorkRequired(const CBlockIndex* pindexLast, int64_t nFirstBlockTime, const Consensus::Params& params)
{
    if (params.fPowNoRetargeting)
        return pindexLast->nBits;

    // Limit adjustment step
    int64_t nActualTimespan = pindexLast->GetBlockTime() - nFirstBlockTime;
    if (nActualTimespan < params.nPowTargetTimespan/4)
        nActualTimespan = params.nPowTargetTimespan/4;
    if (nActualTimespan > params.nPowTargetTimespan*4)
        nActualTimespan = params.nPowTargetTimespan*4;

    // Retarget
    const arith_uint256 bnPowLimit = UintToArith256(params.powLimit);
    arith_uint256 bnNew;

    // Special difficulty rule for Testnet4
    if (params.enforce_BIP94) {
        // Here we use the first block of the difficulty period. This way
        // the real difficulty is always preserved in the first block as
        // it is not allowed to use the min-difficulty exception.
        int nHeightFirst = pindexLast->nHeight - (params.DifficultyAdjustmentInterval()-1);
        const CBlockIndex* pindexFirst = pindexLast->GetAncestor(nHeightFirst);
        bnNew.SetCompact(pindexFirst->nBits);
    } else {
        bnNew.SetCompact(pindexLast->nBits);
    }

    bnNew *= nActualTimespan;
    bnNew /= params.nPowTargetTimespan;

    if (bnNew > bnPowLimit)
        bnNew = bnPowLimit;

    return bnNew.GetCompact();
}

// Check that on difficulty adjustments, the new difficulty does not increase
// or decrease beyond the permitted limits.
bool PermittedDifficultyTransition(const Consensus::Params& params, int64_t height, uint32_t old_nbits, uint32_t new_nbits)
{
    if (params.fPowAllowMinDifficultyBlocks) return true;

    if (height % params.DifficultyAdjustmentInterval() == 0) {
        int64_t smallest_timespan = params.nPowTargetTimespan/4;
        int64_t largest_timespan = params.nPowTargetTimespan*4;

        const arith_uint256 pow_limit = UintToArith256(params.powLimit);
        arith_uint256 observed_new_target;
        observed_new_target.SetCompact(new_nbits);

        // Calculate the largest difficulty value possible:
        arith_uint256 largest_difficulty_target;
        largest_difficulty_target.SetCompact(old_nbits);
        largest_difficulty_target *= largest_timespan;
        largest_difficulty_target /= params.nPowTargetTimespan;

        if (largest_difficulty_target > pow_limit) {
            largest_difficulty_target = pow_limit;
        }

        // Round and then compare this new calculated value to what is
        // observed.
        arith_uint256 maximum_new_target;
        maximum_new_target.SetCompact(largest_difficulty_target.GetCompact());
        if (maximum_new_target < observed_new_target) return false;

        // Calculate the smallest difficulty value possible:
        arith_uint256 smallest_difficulty_target;
        smallest_difficulty_target.SetCompact(old_nbits);
        smallest_difficulty_target *= smallest_timespan;
        smallest_difficulty_target /= params.nPowTargetTimespan;

        if (smallest_difficulty_target > pow_limit) {
            smallest_difficulty_target = pow_limit;
        }

        // Round and then compare this new calculated value to what is
        // observed.
        arith_uint256 minimum_new_target;
        minimum_new_target.SetCompact(smallest_difficulty_target.GetCompact());
        if (minimum_new_target > observed_new_target) return false;
    } else if (old_nbits != new_nbits) {
        return false;
    }
    return true;
}

// Bypasses the actual proof of work check during fuzz testing with a simplified validation checking whether
// the most significant bit of the last byte of the hash is set.
bool CheckProofOfWork(uint256 hash, unsigned int nBits, const Consensus::Params& params)
{
    if (EnableFuzzDeterminism()) return (hash.data()[31] & 0x80) == 0;
    return CheckProofOfWorkImpl(hash, nBits, params);
}

std::optional<arith_uint256> DeriveTarget(unsigned int nBits, const uint256 pow_limit)
{
    bool fNegative;
    bool fOverflow;
    arith_uint256 bnTarget;

    bnTarget.SetCompact(nBits, &fNegative, &fOverflow);

    // Check range
    if (fNegative || bnTarget == 0 || fOverflow || bnTarget > UintToArith256(pow_limit))
        return {};

    return bnTarget;
}

bool CheckProofOfWorkImpl(uint256 hash, unsigned int nBits, const Consensus::Params& params)
{
    auto bnTarget{DeriveTarget(nBits, params.powLimit)};
    if (!bnTarget) return false;

    // Check proof of work matches claimed amount
    if (UintToArith256(hash) > bnTarget)
        return false;

    return true;
}
