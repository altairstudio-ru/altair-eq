#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <vector>

namespace altair::hf {

// Immutable measurement bank and coefficient generation for a non-audio thread.
class FirCore {
public:
    static constexpr std::size_t tapCount = 128;
    static constexpr std::size_t delay = 8;
    using Taps = std::array<std::array<double, tapCount>, 2>;

    FirCore(const void* bytes, std::size_t size) {
        if (bytes == nullptr || size < 8 || std::memcmp(bytes, "ALTHF001", 8) != 0)
            throw std::invalid_argument("Invalid HF bank signature");
        Reader reader{static_cast<const unsigned char*>(bytes) + 8, size - 8};
        for (std::size_t i = 0; i < rates.size(); ++i) {
            auto& bank = banks[i];
            const auto count = static_cast<std::size_t>(reader.integer(4));
            constexpr std::size_t bytesPerFrequency = 8 * (1 + 3 * 11 * 2 * 4 + 7 * 3 * 2 * 2);
            if (count == 0 || count > reader.remaining / bytesPerFrequency)
                throw std::invalid_argument("Invalid HF bank frequency count");
            bank.frequencies = reader.values(count);
            double previous = 0;
            for (const double frequency : bank.frequencies) {
                if (!(frequency > previous && frequency < rates[i] / 2.0))
                    throw std::invalid_argument("Invalid HF bank frequency grid");
                previous = frequency;
            }
            for (auto& resonator : bank.resonators)
                for (auto& coefficient : resonator)
                    coefficient = reader.number();
            bank.cut = reader.values(3 * levels.size() * count * 2 * 4);
            bank.loading = reader.values(7 * 3 * count * 2 * 2);
        }
        if (reader.remaining != 0)
            throw std::invalid_argument("Unexpected trailing HF bank data");
    }

    Taps calculate(int rate, int boostKHz, double boost, double width,
                   int cutKHz, double cut) const {
        const auto& bank = banks[indexOf(rates, rate)];
        const auto boostIndex = indexOf(boostFrequencies, boostKHz);
        const auto cutIndex = indexOf(cutFrequencies, cutKHz);
        for (double value : {boost, width, cut})
            if (!(value >= 0 && value <= 10))
                throw std::invalid_argument("HF controls must be in [0, 10]");

        Taps taps{};
        if (boost == 0 && cut == 0) {
            taps[0][delay] = taps[1][delay] = 1;
            return taps;
        }

        const auto& model = bank.resonators[boostIndex];
        const auto damping = [&](double amount, double bandwidth) {
            const auto x = std::max(amount, 2.0) / 10;
            return (model[2] * x + model[3]) * x + model[4]
                + (model[5] * bandwidth + model[6]) * bandwidth + model[7];
        };
        const auto currentDamping = damping(boost, width);
        const auto referenceDamping = damping(7, 3);
        const auto centerSquared = model[1] * model[1];
        if (boost > 0 && !(currentDamping > 0 && referenceDamping > 0))
            throw std::invalid_argument("Nonpositive HF resonator damping");

        const auto upper = std::upper_bound(levels.begin(), levels.end(), cut);
        const auto level = std::min(static_cast<std::size_t>(upper - levels.begin() - 1), levels.size() - 2);
        const auto span = levels[level + 1] - levels[level];
        const auto x = (cut - levels[level]) / span;
        const auto x2 = x * x;
        const auto x3 = x2 * x;
        const auto h00 = 2 * x3 - 3 * x2 + 1;
        const auto h10 = (x3 - 2 * x2 + x) * span;
        const auto h01 = -2 * x3 + 3 * x2;
        const auto h11 = (x3 - x2) * span;

        const auto count = bank.frequencies.size();
        std::vector<Complex> target(count);
        std::vector<Complex> spectrum(fftSize);
        for (std::size_t channel = 0; channel < 2; ++channel) {
            for (std::size_t i = 0; i < count; ++i) {
                const auto lane = i * 2 + channel;
                const auto cutOffset = ((cutIndex * levels.size() + level) * count * 2 + lane) * 4;
                const auto* low = &bank.cut[cutOffset];
                const auto* high = low + count * 2 * 4;
                const auto cutLog = h00 * complexAt(low) + h10 * complexAt(low + 2)
                    + h01 * complexAt(high) + h11 * complexAt(high + 2);
                const auto cutResponse = std::exp(cutLog);
                target[i] = cutResponse;
                if (boost > 0) {
                    const Complex s(0, bank.frequencies[i] / (boostKHz * 1000.0));
                    const auto centerTerm = s * s + centerSquared;
                    const auto denominator = centerTerm + s * currentDamping;
                    const auto sensitivity = (centerTerm + s * referenceDamping) / denominator;
                    const auto loadOffset = ((boostIndex * cutFrequencies.size() + cutIndex) * count * 2 + lane) * 2;
                    const auto impedance = complexAt(&bank.loading[loadOffset])
                        * negativeExpm1(cutLog) * sensitivity;
                    const auto peak = 1.0 + model[0] * boost * boost * s
                        / (denominator * (1.0 + impedance));
                    // exp(log(abs(peak)) + i*unwrap(arg(peak))) equals peak.
                    target[i] *= peak;
                }
                if (!std::isfinite(target[i].real()) || !std::isfinite(target[i].imag()))
                    throw std::invalid_argument("Nonfinite HF target");
            }
            toSpectrum(bank.frequencies, target, rate, spectrum);
            inverseFft(spectrum);
            for (std::size_t i = 0; i < tapCount; ++i) {
                const auto source = (fftSize + i - delay) % fftSize;
                const auto taper = i < tapCount - 16 ? 1.0 : (tapCount - 1 - i) / 15.0;
                taps[channel][i] = spectrum[source].real() / fftSize * taper;
            }
        }
        return taps;
    }

private:
    using Complex = std::complex<double>;
    static constexpr std::size_t fftSize = 8192;
    static constexpr double pi = 3.141592653589793238462643383279502884;
    static constexpr std::array<int, 3> rates{44100, 48000, 96000};
    static constexpr std::array<int, 7> boostFrequencies{3, 4, 5, 8, 10, 12, 16};
    static constexpr std::array<int, 3> cutFrequencies{5, 10, 20};
    static constexpr std::array<double, 11> levels{0, 1, 2, 3, 5, 6, 7, 8, 9, 9.5, 10};

    struct RateBank {
        std::vector<double> frequencies;
        std::array<std::array<double, 8>, 7> resonators;
        std::vector<double> cut;
        std::vector<double> loading;
    };
    std::array<RateBank, rates.size()> banks;

    struct Reader {
        const unsigned char* data;
        std::size_t remaining;

        std::uint64_t integer(std::size_t width) {
            if (width > remaining)
                throw std::invalid_argument("Truncated HF bank");
            std::uint64_t value = 0;
            for (std::size_t i = 0; i < width; ++i)
                value |= static_cast<std::uint64_t>(data[i]) << (8 * i);
            data += width;
            remaining -= width;
            return value;
        }

        double number() {
            static_assert(sizeof(double) == 8 && std::numeric_limits<double>::is_iec559);
            const auto bits = integer(8);
            double value;
            std::memcpy(&value, &bits, sizeof value);
            if (!std::isfinite(value))
                throw std::invalid_argument("Nonfinite HF bank coefficient");
            return value;
        }

        std::vector<double> values(std::size_t count) {
            if (count > remaining / 8)
                throw std::invalid_argument("Truncated HF bank");
            std::vector<double> result(count);
            for (auto& value : result)
                value = number();
            return result;
        }
    };

    template<std::size_t N>
    static std::size_t indexOf(const std::array<int, N>& values, int value) {
        const auto found = std::find(values.begin(), values.end(), value);
        if (found == values.end())
            throw std::invalid_argument("Unsupported HF rate or selector");
        return static_cast<std::size_t>(found - values.begin());
    }

    static Complex complexAt(const double* values) { return {values[0], values[1]}; }

    static Complex negativeExpm1(Complex value) {
        const auto y = value.imag();
        const auto sinHalf = std::sin(y / 2);
        const auto real = std::expm1(value.real()) * std::cos(y) - 2 * sinHalf * sinHalf;
        return {-real, -std::exp(value.real()) * std::sin(y)};
    }

    static void toSpectrum(const std::vector<double>& frequencies,
                           const std::vector<Complex>& target, int rate,
                           std::vector<Complex>& spectrum) {
        std::size_t next = 0;
        const auto count = frequencies.size();
        for (std::size_t bin = 0; bin <= fftSize / 2; ++bin) {
            const auto frequency = bin * (static_cast<double>(rate) / fftSize);
            while (next < count && frequencies[next] < frequency)
                ++next;
            const auto leftFrequency = next == 0 ? 0.0 : frequencies[next - 1];
            const auto rightFrequency = next == count ? rate / 2.0 : frequencies[next];
            const auto left = next == 0 ? Complex(1) : target[next - 1];
            const auto right = next == count ? Complex(std::abs(target.back())) : target[next];
            spectrum[bin] = bin == fftSize / 2 ? right
                : left + (right - left) * ((frequency - leftFrequency) / (rightFrequency - leftFrequency));
            if (bin != 0 && bin != fftSize / 2)
                spectrum[fftSize - bin] = std::conj(spectrum[bin]);
        }
    }

    static void inverseFft(std::vector<Complex>& values) {
        for (std::size_t i = 1, j = 0; i < fftSize; ++i) {
            auto bit = fftSize / 2;
            for (; j & bit; bit >>= 1)
                j ^= bit;
            j ^= bit;
            if (i < j)
                std::swap(values[i], values[j]);
        }
        for (std::size_t length = 2; length <= fftSize; length *= 2) {
            const auto half = length / 2;
            for (std::size_t i = 0; i < half; ++i) {
                const auto twiddle = std::polar(1.0, 2 * pi * i / length);
                for (std::size_t start = 0; start < fftSize; start += length) {
                    auto& even = values[start + i];
                    auto& odd = values[start + i + half];
                    const auto rotated = odd * twiddle;
                    odd = even - rotated;
                    even += rotated;
                }
            }
        }
    }
};

} // namespace altair::hf
