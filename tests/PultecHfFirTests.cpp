#include "PultecHfFir.h"

#include <cmath>
#include <iostream>
#include <limits>

using altair::hf::PultecHfFir;

namespace {
bool checkNeutral() {
    PultecHfFir filter;
    std::array<float, 272> left{}, right{};
    left[0] = -0.0f;
    right[5] = 0.5f;
    left[170] = -0.625f;
    const auto inputLeft = left;
    const auto inputRight = right;
    filter.processBlock(left.data(), right.data(), 97);
    filter.processBlock(left.data() + 97, right.data() + 97, left.size() - 97);
    for (std::size_t i = 0; i < left.size(); ++i) {
        const auto l = i < 8 ? 0.0f : inputLeft[i - 8];
        const auto r = i < 8 ? 0.0f : inputRight[i - 8];
        if (left[i] != l || right[i] != r || std::signbit(left[i]) != std::signbit(l))
            return false;
    }
    return true;
}

bool checkImpulse() {
    PultecHfFir filter;
    PultecHfFir::Taps taps{};
    for (std::size_t i = 0; i < PultecHfFir::tapCount; ++i) {
        taps[0][i] = static_cast<double>(i) / 128.0;
        taps[1][i] = -0.25 - taps[0][i];
    }
    if (!filter.setTaps(taps, 0))
        return false;
    for (std::size_t i = 0; i < 3 * PultecHfFir::tapCount; ++i) {
        const auto tap = i % PultecHfFir::tapCount;
        const auto expected = PultecHfFir::Stereo{taps[0][tap], taps[1][tap] * 0.5};
        if (filter.processSample(tap == 0 ? 1.0 : 0.0, tap == 0 ? 0.5 : 0.0) != expected)
            return false;
    }
    return true;
}

bool checkRamp() {
    PultecHfFir filter;
    for (std::size_t i = 0; i < 9; ++i)
        filter.processSample(1.0, 1.0);

    auto taps = PultecHfFir::neutralTaps();
    taps[0][8] = 2.0;
    taps[1][8] = 0.5;
    if (!filter.setTaps(taps, 4)
        || filter.processSample(1.0, 1.0) != PultecHfFir::Stereo{1.25, 0.875}
        || !filter.setTaps(taps, 4)
        || filter.processSample(1.0, 1.0) != PultecHfFir::Stereo{1.5, 0.75})
        return false;

    auto invalid = taps;
    invalid[1][127] = std::numeric_limits<double>::quiet_NaN();
    if (filter.setTaps(invalid, 0)
        || !filter.setTaps(PultecHfFir::neutralTaps(), 2)
        || filter.processSample(1.0, 1.0) != PultecHfFir::Stereo{1.25, 0.875}
        || filter.processSample(1.0, 1.0) != PultecHfFir::Stereo{1.0, 1.0})
        return false;

    if (!filter.setTaps(taps, 20))
        return false;
    filter.reset();
    for (std::size_t i = 0; i < 8; ++i)
        if (filter.processSample(1.0, 1.0) != PultecHfFir::Stereo{})
            return false;
    return filter.processSample(1.0, 1.0) == PultecHfFir::Stereo{2.0, 0.5};
}
}

int main() {
    if (checkNeutral() && checkImpulse() && checkRamp())
        return 0;
    std::cerr << "HF FIR neutral, convolution or coefficient ramp failed\n";
    return 1;
}
