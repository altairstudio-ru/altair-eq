#pragma once

#include <array>
#include <cmath>
#include <cstddef>

namespace altair::hf {

class PultecHfFir {
public:
    static constexpr std::size_t tapCount = 128;
    static constexpr std::size_t latencySamples = 8;
    using Stereo = std::array<double, 2>;
    using Taps = std::array<std::array<double, tapCount>, 2>;

    static constexpr Taps neutralTaps() noexcept {
        Taps taps{};
        taps[0][latencySamples] = 1.0;
        taps[1][latencySamples] = 1.0;
        return taps;
    }

    // Called on the processing thread or while processing is stopped.
    bool setTaps(const Taps& taps, std::size_t rampSamples) noexcept {
        for (const auto& channel : taps)
            for (double tap : channel)
                if (!std::isfinite(tap))
                    return false;
        if (rampSamples != 0 && taps == target_)
            return true;

        target_ = taps;
        targetNeutral_ = target_ == neutralTaps();
        start_ = current_;
        total_ = remaining_ = rampSamples;
        if (remaining_ == 0)
            finishRamp();
        return true;
    }

    void reset() noexcept {
        history_ = {};
        position_ = 0;
        finishRamp();
    }

    Stereo processSample(double left, double right) noexcept {
        advanceRamp();
        history_[0][position_] = left;
        history_[1][position_] = right;
        Stereo result{};
        if (currentNeutral_) {
            const auto read = (position_ + tapCount - latencySamples) % tapCount;
            result = {history_[0][read], history_[1][read]};
        } else {
            auto read = position_;
            for (std::size_t k = 0; k < tapCount; ++k) {
                result[0] += current_[0][k] * history_[0][read];
                result[1] += current_[1][k] * history_[1][read];
                read = (read + tapCount - 1) % tapCount;
            }
        }
        position_ = (position_ + 1) % tapCount;
        return result;
    }

    template<typename Sample>
    void processBlock(Sample* left, Sample* right, std::size_t count) noexcept {
        for (std::size_t i = 0; i < count; ++i) {
            const auto output = processSample(left[i], right[i]);
            left[i] = static_cast<Sample>(output[0]);
            right[i] = static_cast<Sample>(output[1]);
        }
    }

private:
    void finishRamp() noexcept {
        current_ = target_;
        currentNeutral_ = targetNeutral_;
        remaining_ = 0;
    }

    void advanceRamp() noexcept {
        if (remaining_ == 0)
            return;
        if (--remaining_ == 0) {
            finishRamp();
            return;
        }
        const auto progress = static_cast<double>(total_ - remaining_) / static_cast<double>(total_);
        for (std::size_t c = 0; c < current_.size(); ++c)
            for (std::size_t k = 0; k < tapCount; ++k)
                current_[c][k] = (1.0 - progress) * start_[c][k] + progress * target_[c][k];
        currentNeutral_ = false;
    }

    Taps history_{};
    Taps current_ = neutralTaps();
    Taps start_{};
    Taps target_ = neutralTaps();
    std::size_t position_ = 0;
    std::size_t total_ = 0;
    std::size_t remaining_ = 0;
    bool targetNeutral_ = true;
    bool currentNeutral_ = true;
};

} // namespace altair::hf
