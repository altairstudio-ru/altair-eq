#include <juce_audio_processors/juce_audio_processors.h>
#include "FrozenLfBank.h"
#include "HfFirCore.h"
#include "PultecHfFir.h"
#include "Editor.h"
#include <chrono>
#include <thread>
#if JUCE_WINDOWS
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace {
using State = juce::AudioProcessorValueTreeState;

State::ParameterLayout parameters()
{
    using ID = juce::ParameterID;
    State::ParameterLayout layout;
    layout.add(std::make_unique<juce::AudioParameterChoice>(ID{"lfFrequency", 1}, "LF Frequency",
        juce::StringArray{"20", "30", "60", "100"}, 1));
    auto control = [&](const char* id, const char* name, float low, float high, float step, int digits,
                       int version = 1) {
        auto format = juce::AudioParameterFloatAttributes().withStringFromValueFunction(
            [digits](float value, int) { return juce::String(value, digits); });
        layout.add(std::make_unique<juce::AudioParameterFloat>(ID{id, version}, name,
            juce::NormalisableRange<float>{low, high, step}, 0.f, format));
    };
    control("lfBoost", "LF Boost", 0, 10, 0, 2);
    control("lfAtten", "LF Attenuation", 0, 10, 0, 2);
    layout.add(std::make_unique<juce::AudioParameterBool>(ID{"eqIn", 1}, "EQ In", true));
    control("outputTrim", "Output Trim (dB)", -12, 12, 0.1f, 1);
    layout.add(std::make_unique<juce::AudioParameterBool>(ID{"bypass", 1}, "Bypass", false));
    layout.add(std::make_unique<juce::AudioParameterChoice>(ID{"hfBoostFreq", 2}, "HF Boost Frequency (kHz)",
        juce::StringArray{"3", "4", "5", "8", "10", "12", "16"}, 3));
    control("hfBoost", "HF Boost", 0, 10, 0, 2, 2);
    control("hfBandwidth", "HF Bandwidth", 0, 10, 0, 2, 2);
    layout.add(std::make_unique<juce::AudioParameterChoice>(ID{"hfAttenFreq", 2}, "HF Attenuation Frequency (kHz)",
        juce::StringArray{"5", "10", "20"}, 1));
    control("hfAtten", "HF Attenuation", 0, 10, 0, 2, 2);
    return layout;
}

class Processor final : public juce::AudioProcessor {
    State state{*this, nullptr, "AltairEqLF", parameters()};
    std::atomic<float>* frequency = state.getRawParameterValue("lfFrequency");
    std::atomic<float>* boost = state.getRawParameterValue("lfBoost");
    std::atomic<float>* atten = state.getRawParameterValue("lfAtten");
    std::atomic<float>* enabled = state.getRawParameterValue("eqIn");
    std::atomic<float>* trim = state.getRawParameterValue("outputTrim");
    std::atomic<float>* bypass = state.getRawParameterValue("bypass");
    std::atomic<float>* hfFrequency = state.getRawParameterValue("hfBoostFreq");
    std::atomic<float>* hfBoost = state.getRawParameterValue("hfBoost");
    std::atomic<float>* hfWidth = state.getRawParameterValue("hfBandwidth");
    std::atomic<float>* hfCutFrequency = state.getRawParameterValue("hfAttenFreq");
    std::atomic<float>* hfCut = state.getRawParameterValue("hfAtten");
    altair::lf::FrozenLfBank bank;
    using Fir = altair::hf::PultecHfFir;
    using Controls = std::array<float, 5>;
    Fir hf, dryDelay, lfDelay;
    juce::SmoothedValue<double> hfWet;
    std::thread coefficientWorker;
    std::atomic<bool> stopWorker{false};
    juce::SpinLock handoff;
    Fir::Taps pending{};
    Controls pendingControls{}, appliedControls{};
    std::atomic<unsigned> liveGeneration{0};
    unsigned pendingGeneration = 0;
    bool wasOffline = false;
    bool ready = false;
    int lastCps = -1;
    float lastBoost = -1, lastAtten = -1;

    Controls readHf() const {
        return {hfFrequency->load(), hfBoost->load(), hfWidth->load(),
                hfCutFrequency->load(), hfCut->load()};
    }
    static const altair::hf::FirCore& core() {
        static const auto model = [] {
#if JUCE_WINDOWS
            static const int moduleAnchor = 0;
            HMODULE module = nullptr;
            if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                    GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                                    reinterpret_cast<LPCWSTR>(&moduleAnchor), &module))
                throw std::runtime_error("Cannot locate AltaiR EQ module");
            const auto resource = FindResourceW(module, MAKEINTRESOURCEW(101), MAKEINTRESOURCEW(10));
            if (resource == nullptr)
                throw std::runtime_error("AltaiR EQ HF bank resource is missing");
            const auto handle = LoadResource(module, resource);
            const auto* bytes = handle != nullptr ? LockResource(handle) : nullptr;
            if (bytes == nullptr)
                throw std::runtime_error("Cannot load AltaiR EQ HF bank resource");
            return altair::hf::FirCore(bytes, SizeofResource(module, resource));
#else
            return altair::hf::FirCore(nullptr, 0);
#endif
        }();
        return model;
    }
    static Fir::Taps calculateHf(int rate, const Controls& controls) {
        constexpr int boostFreqs[]{3, 4, 5, 8, 10, 12, 16};
        constexpr int cutFreqs[]{5, 10, 20};
        try {
            return core().calculate(rate, boostFreqs[juce::jlimit(0, 6, juce::roundToInt(controls[0]))],
                controls[1], controls[2], cutFreqs[juce::jlimit(0, 2, juce::roundToInt(controls[3]))], controls[4]);
        } catch (const std::exception&) {
            jassertfalse;
            return Fir::neutralTaps();
        }
    }
    void stopCoefficientWorker() {
        stopWorker.store(true);
        if (coefficientWorker.joinable())
            coefficientWorker.join();
    }
    void render(juce::AudioBuffer<float>& buffer, bool dry)
    {
        if (buffer.getNumChannels() == 0) return;
        const auto hfSettings = readHf();
        const auto ramp = static_cast<std::size_t>(getSampleRate() * 0.02);
        if (ready && isNonRealtime()) {
            wasOffline = true;
            // Offline exports can process faster than the wall-clock worker.
            if (hfSettings != appliedControls) {
                hf.setTaps(calculateHf(static_cast<int>(getSampleRate()), hfSettings), ramp);
                appliedControls = hfSettings;
            }
        } else if (ready) {
            // A host can resume playback after export without another prepareToPlay.
            if (wasOffline) {
                ++liveGeneration;
                wasOffline = false;
            }
            const juce::SpinLock::ScopedTryLockType lock(handoff);
            // During a sweep the worker normally trails the host by at least one
            // block. Follow its latest complete filter rather than waiting for
            // an exact match. Keep the current filter if already at the target.
            if (lock.isLocked() && pendingGeneration == liveGeneration.load() &&
                pendingControls != appliedControls) {
                if (hfSettings == appliedControls) {
                    // A short excursion already ended. Discard its result and
                    // request a fresh snapshot even if the worker saw no change.
                    ++liveGeneration;
                } else {
                    hf.setTaps(pending, ramp);
                    appliedControls = pendingControls;
                }
            }
        }
        constexpr int frequencies[] = {20, 30, 60, 100};
        const int cps = frequencies[juce::jlimit(0, 3, juce::roundToInt(frequency->load()))];
        const float b = boost->load(), a = atten->load();
        if (ready && (cps != lastCps || b != lastBoost || a != lastAtten)) {
            bank.setControls(cps, b, a);
            lastCps = cps;
            lastBoost = b;
            lastAtten = a;
        }
        bank.setEnabled(enabled->load() >= 0.5f);
        bank.setTrimDb(trim->load());
        hfWet.setTargetValue(enabled->load() >= 0.5f ? 1.0 : 0.0);
        auto* left = buffer.getWritePointer(0);
        auto* right = buffer.getNumChannels() == 2 ? buffer.getWritePointer(1) : nullptr;
        for (int i = 0; i < buffer.getNumSamples(); ++i) {
            double l = left[i], r = right ? right[i] : 0.0;
            const auto aligned = dryDelay.processSample(l, r);
            if (ready) bank.process(l, r);
            const auto wet = hf.processSample(l, r);
            const auto mix = hfWet.getNextValue();
            const auto lfOnly = lfDelay.processSample(l, r);
            left[i] = static_cast<float>(dry ? aligned[0] : lfOnly[0] + mix * (wet[0] - lfOnly[0]));
            if (right) right[i] = static_cast<float>(dry ? aligned[1] : lfOnly[1] + mix * (wet[1] - lfOnly[1]));
        }
    }
public:
    Processor() : AudioProcessor(BusesProperties().withInput("Input", juce::AudioChannelSet::stereo(), true)
                                                  .withOutput("Output", juce::AudioChannelSet::stereo(), true)) {
        setLatencySamples(static_cast<int>(Fir::latencySamples));
    }
    ~Processor() override { stopCoefficientWorker(); }
    const juce::String getName() const override { return "AltaiR EQ"; }
    bool isBusesLayoutSupported(const BusesLayout& layout) const override {
        auto out = layout.getMainOutputChannelSet();
        return out == layout.getMainInputChannelSet()
            && (out == juce::AudioChannelSet::mono() || out == juce::AudioChannelSet::stereo());
    }
    void prepareToPlay(double rate, int) override {
        stopCoefficientWorker();
        ready = (rate == 44100 || rate == 48000 || rate == 96000) && bank.prepare(static_cast<int>(rate));
        auto settings = readHf();
        pending = ready ? calculateHf(static_cast<int>(rate), settings) : Fir::neutralTaps();
        pendingControls = settings;
        wasOffline = false;
        pendingGeneration = liveGeneration.load();
        hf.setTaps(pending, 0);
        appliedControls = settings;
        hfWet.reset(rate, 0.02);
        reset();
        if (!ready) return;
        stopWorker.store(false);
        coefficientWorker = std::thread([this, rate, settings, generation = pendingGeneration]() mutable {
            while (!stopWorker.load()) {
                const auto nextGeneration = liveGeneration.load();
                const auto next = readHf();
                if (next != settings || nextGeneration != generation) {
                    const auto taps = calculateHf(static_cast<int>(rate), next);
                    const juce::SpinLock::ScopedLockType lock(handoff);
                    pending = taps;
                    pendingControls = next;
                    pendingGeneration = generation = nextGeneration;
                    settings = next;
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(4));
            }
        });
    }
    void releaseResources() override { stopCoefficientWorker(); ready = false; }
    void reset() override {
        if (ready) bank.prepare(static_cast<int>(getSampleRate()));
        lastCps = -1;
        hf.reset();
        dryDelay.reset();
        lfDelay.reset();
        hfWet.setCurrentAndTargetValue(enabled->load() >= 0.5f ? 1.0 : 0.0);
    }
    void processBlock(juce::AudioBuffer<float>& b, juce::MidiBuffer&) override { render(b, bypass->load() >= 0.5f); }
    void processBlockBypassed(juce::AudioBuffer<float>& b, juce::MidiBuffer&) override { render(b, true); }
    juce::AudioProcessorParameter* getBypassParameter() const override { return state.getParameter("bypass"); }
    bool hasEditor() const override { return true; }
    juce::AudioProcessorEditor* createEditor() override { return new RackEditor(*this, state); }
    void getStateInformation(juce::MemoryBlock& out) override {
        auto tree = state.copyState();
        tree.setProperty("version", 2, nullptr);
        if (auto xml = tree.createXml()) copyXmlToBinary(*xml, out);
    }
    void setStateInformation(const void* bytes, int size) override {
        if (auto xml = getXmlFromBinary(bytes, size)) {
            auto tree = juce::ValueTree::fromXml(*xml);
            const auto version = int(tree.getProperty("version", 0));
            if (tree.hasType("AltairEqLF") && (version == 1 || version == 2)) {
                for (const auto* id : {"hfBoostFreq", "hfBoost", "hfBandwidth", "hfAttenFreq", "hfAtten"}) {
                    if (tree.getChildWithProperty("id", id).isValid()) continue;
                    const auto* parameter = state.getParameter(id);
                    juce::ValueTree child{"PARAM"};
                    child.setProperty("id", id, nullptr);
                    child.setProperty("value", parameter->convertFrom0to1(parameter->getDefaultValue()), nullptr);
                    tree.appendChild(child, nullptr);
                }
                state.replaceState(tree);
            }
        }
    }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 0.5; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return {}; }
    void changeProgramName(int, const juce::String&) override {}
};
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new Processor(); }
