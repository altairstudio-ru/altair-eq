#include "../dsp/HfFirCore.h"

#include <fstream>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <string>

int main(int argc, char** argv) {
    if (argc != 8) {
        std::cerr << "Usage: hf_fir_cli bank.bin RATE BOOST_KHZ BOOST WIDTH CUT_KHZ CUT\n";
        return 2;
    }
    try {
        std::ifstream input(argv[1], std::ios::binary);
        if (!input)
            throw std::runtime_error("Cannot open HF bank");
        const std::vector<char> bytes{std::istreambuf_iterator<char>(input), {}};
        const altair::hf::FirCore core(bytes.data(), bytes.size());
        const auto taps = core.calculate(std::stoi(argv[2]), std::stoi(argv[3]),
                                         std::stod(argv[4]), std::stod(argv[5]),
                                         std::stoi(argv[6]), std::stod(argv[7]));
        std::cout << std::setprecision(17);
        for (std::size_t i = 0; i < altair::hf::FirCore::tapCount; ++i)
            std::cout << taps[0][i] << ' ' << taps[1][i] << '\n';
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
