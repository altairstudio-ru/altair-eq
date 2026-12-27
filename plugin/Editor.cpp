#include "Editor.h"
#include "AltairAssets.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <iterator>

namespace
{
const juce::Colour label { 0xffebe2d8 };
const juce::Colour secondary { 0xffb3a394 };
const juce::Colour boostAccent { 0xffffb51a };
const juce::Colour attenAccent { 0xff15d8e8 };
const juce::Colour trimAccent { 0xffe4d7cc };

void addArc(juce::Path& path, juce::Point<float> centre, float radius,
            float start, float end)
{
    constexpr int segments = 72;
    for (int i = 0; i <= segments; ++i)
    {
        const auto t = start + (end - start) * static_cast<float>(i) / segments;
        const juce::Point<float> p { centre.x + radius * std::cos(t),
                                     centre.y + radius * std::sin(t) };
        if (i == 0) path.startNewSubPath(p);
        else path.lineTo(p);
    }
}

template <std::size_t N>
void configureFrequency(juce::Slider& slider, const std::array<int, N>& frequencies,
                        juce::String suffix)
{
    slider.getProperties().set("selector", true);
    slider.textFromValueFunction = [frequencies, suffix](double value) {
        return juce::String(frequencies[juce::jlimit(0, int(N - 1), juce::roundToInt(value))]) + suffix;
    };
    slider.valueFromTextFunction = [&slider, frequencies](const juce::String& text) {
        const auto value = text.getIntValue();
        const auto found = std::find(frequencies.begin(), frequencies.end(), value);
        return found == frequencies.end() ? slider.getValue() : double(found - frequencies.begin());
    };
    slider.updateText();
}
}

void RackLookAndFeel::setApprovedArtwork(const juce::Image& artwork)
{
    if (!artwork.isValid())
        return;

    constexpr int sides = 102;
    constexpr int x = 1746, y = 324;
    knobSurface = artwork.getClippedImage({ x, y, sides, sides }).createCopy();
    // Remove the reference's fixed trim pointer using the opposite portion of
    // the brushed face before drawing the live pointer at its current angle.
    for (int row = 0; row < 34; ++row)
        for (int col = 42; col < 61; ++col)
        {
            const auto mix = juce::jlimit(0.0f, 1.0f, float(9 - std::abs(col - 51)) / 5.0f)
                           * juce::jlimit(0.0f, 1.0f, float(34 - row) / 8.0f);
            knobSurface.setPixelAt(col, row, knobSurface.getPixelAt(col, row).interpolatedWith(
                artwork.getPixelAt(x + sides - 1 - col, y + sides - 1 - row), mix));
        }
}

void RackLookAndFeel::drawRotarySlider(juce::Graphics& g, int x, int y, int width, int height,
                                       float sliderPos, float startAngle, float endAngle,
                                       juce::Slider& slider)
{
    const auto bounds = juce::Rectangle<float>(static_cast<float>(x), static_cast<float>(y),
                                               static_cast<float>(width), static_cast<float>(height));
    const auto diameter = juce::jmin(bounds.getWidth() * 0.65f, bounds.getHeight() - 36.0f);
    const auto radius = juce::jmax(10.0f, diameter * 0.5f - 5.0f);
    const auto centre = bounds.getCentre().withY(bounds.getY() + 58.0f);
    const auto accent = slider.findColour(juce::Slider::rotarySliderFillColourId);
    const auto track = slider.findColour(juce::Slider::rotarySliderOutlineColourId);
    // JUCE measures clockwise from twelve o'clock. The drawing helpers use
    // ordinary Cartesian angles with a downward-positive screen Y axis.
    startAngle -= juce::MathConstants<float>::halfPi;
    endAngle -= juce::MathConstants<float>::halfPi;
    const auto valueAngle = startAngle + sliderPos * (endAngle - startAngle);
    const bool selector = slider.getProperties()["selector"];
    const bool bandwidth = slider.getProperties()["bandwidth"];

    // Machined scale and restrained value arc.
    juce::Path scale;
    addArc(scale, centre, radius + 7.0f, startAngle, endAngle);
    g.setColour(track.withAlpha(0.65f));
    g.strokePath(scale, juce::PathStrokeType(2.0f, juce::PathStrokeType::curved,
                                             juce::PathStrokeType::rounded));
    juce::Path active;
    addArc(active, centre, radius + 7.0f, startAngle, valueAngle);
    g.setColour(accent);
    g.strokePath(active, juce::PathStrokeType(3.0f, juce::PathStrokeType::curved,
                                              juce::PathStrokeType::rounded));

    const int tickCount = selector ? juce::roundToInt(slider.getMaximum()) + 1 : 11;
    for (int i = 0; i < tickCount; ++i)
    {
        const auto p = tickCount == 1 ? 0.0f : static_cast<float>(i) / (tickCount - 1);
        const auto a = startAngle + p * (endAngle - startAngle);
        const auto outer = centre + juce::Point<float>(std::cos(a), std::sin(a)) * (radius + 12.0f);
        const auto inner = centre + juce::Point<float>(std::cos(a), std::sin(a)) *
            (radius + (i % 5 == 0 || tickCount == 4 ? 4.0f : 7.0f));
        if (selector)
        {
            g.setColour(i == juce::roundToInt(slider.getValue()) ? accent : label);
            g.fillEllipse(inner.x - 1.6f, inner.y - 1.6f, 3.2f, 3.2f);
            const auto number = slider.getTextFromValue(i).upToFirstOccurrenceOf(" ", false, false);
            g.setFont(juce::Font(10.0f, juce::Font::bold));
            g.drawText(number, juce::Rectangle<float>(24, 12).withCentre(
                centre + juce::Point<float>(std::cos(a), std::sin(a)) * (radius + 15.0f)),
                juce::Justification::centred, false);
        }
        else
        {
            g.setColour(i % 5 == 0 ? label : secondary);
            g.drawLine(inner.x, inner.y, outer.x, outer.y, i % 5 == 0 ? 1.5f : 1.0f);
        }
    }

    // Recessed dial, rolled metal edge, and a raised pointer cap.
    g.setColour(label);
    g.setFont(juce::Font(11.0f, juce::Font::bold));
    auto drawLimit = [&](float angle, const juce::String& text, bool left) {
        const auto tip = centre + juce::Point<float>(std::cos(angle), std::sin(angle)) * (radius + 12.0f);
        const int edge = juce::roundToInt(tip.x);
        g.drawText(text, left ? edge - 33 : edge + 2, juce::roundToInt(tip.y) - 5, 31, 14,
                   left ? juce::Justification::centredRight : juce::Justification::centredLeft);
    };
    if (!selector && !bandwidth)
    {
        drawLimit(startAngle, juce::String(int(slider.getMinimum())), true);
        drawLimit(endAngle, slider.getMinimum() < 0 ? "+12" : "10", false);
    }
    if (bandwidth)
        g.drawFittedText("SHARP - BROAD", 0, juce::roundToInt(centre.y + radius + 13),
                         width, 14, juce::Justification::centred, 1);

    const auto dial = juce::Rectangle<float>(centre.x - radius, centre.y - radius,
                                             radius * 2.0f, radius * 2.0f);
    g.setColour(juce::Colours::black.withAlpha(0.60f));
    g.fillEllipse(dial.expanded(4.0f));
    g.setGradientFill(juce::ColourGradient(juce::Colour(0xffb4a28e), dial.getX(), dial.getY(),
                                            juce::Colour(0xff2a221d), dial.getRight(), dial.getBottom(), false));
    g.fillEllipse(dial.expanded(2.0f));
    g.setColour(juce::Colour(0xff0f1116));
    g.fillEllipse(dial);
    auto inner = dial.reduced(4.0f);
    juce::ColourGradient steel(juce::Colour(0xff5e554e), inner.getX(), inner.getY(),
                                juce::Colour(0xff201a16), inner.getRight(), inner.getBottom(), false);
    steel.addColour(0.32, juce::Colour(0xff282320));
    steel.addColour(0.68, juce::Colour(0xff67584f));
    g.setGradientFill(steel);
    g.fillEllipse(inner);
    g.setColour(juce::Colours::white.withAlpha(0.08f));
    g.drawEllipse(inner.reduced(2.0f), 1.0f);
    for (float r = 4.0f; r < inner.getWidth() * 0.5f; r += 1.45f)
    {
        g.setColour(juce::Colours::white.withAlpha(0.045f));
        g.drawEllipse(juce::Rectangle<float>(r * 2, r * 2).withCentre(centre), 0.45f);
    }
    if (knobSurface.isValid())
    {
        juce::Graphics::ScopedSaveState clip(g);
        juce::Path mask;
        mask.addEllipse(inner);
        g.reduceClipRegion(mask);
        g.drawImage(knobSurface, inner);
    }

    const auto pointerStart = centre + juce::Point<float>(std::cos(valueAngle), std::sin(valueAngle)) * (radius * 0.24f);
    const auto pointerEnd = centre + juce::Point<float>(std::cos(valueAngle), std::sin(valueAngle)) * (radius * 0.77f);
    g.setColour(juce::Colours::black.withAlpha(0.5f));
    g.drawLine(pointerStart.x + 1.2f, pointerStart.y + 1.2f,
               pointerEnd.x + 1.2f, pointerEnd.y + 1.2f, 5.0f);
    g.setColour(accent.brighter(0.15f));
    g.drawLine(pointerStart.x, pointerStart.y, pointerEnd.x, pointerEnd.y, 3.0f);
    g.setColour(juce::Colours::white.withAlpha(0.35f));
    g.fillEllipse(centre.x - 3.0f, centre.y - 3.0f, 6.0f, 6.0f);
}

void RackLookAndFeel::drawToggleButton(juce::Graphics& g, juce::ToggleButton& button,
                                       bool highlighted, bool pressed)
{
    const auto on = button.getToggleState();
    const auto x = button.getWidth() / 2.0f;
    const auto led = juce::Rectangle<float>(14, 14).withCentre({ x, 16.0f });
    if (on)
    {
        g.setGradientFill(juce::ColourGradient(juce::Colour(0xa0b7ff37), x, 16.0f,
                                                 juce::Colour(0x00b7ff37), x + 16, 16.0f, true));
        g.fillEllipse(led.expanded(9));
    }
    g.setColour(juce::Colour(0xff0e1009));
    g.fillEllipse(led.expanded(3));
    g.setColour(on ? juce::Colour(0xffbaff3e) : juce::Colour(0xff404833));
    g.fillEllipse(led);
    g.setColour(on ? juce::Colour(0xfff3ffb8) : juce::Colour(0xff636952));
    g.fillEllipse(led.reduced(3).translated(-1, -1));

    auto bezel = juce::Rectangle<float>(98, 38).withCentre({ x, 67.0f });
    g.setColour(juce::Colours::black.withAlpha(0.7f));
    g.fillRoundedRectangle(bezel.translated(0, 2), 17);
    g.setGradientFill(juce::ColourGradient(juce::Colour(0xffaaa092), x, 49,
                                            juce::Colour(0xff42342c), x, 88, false));
    g.fillRoundedRectangle(bezel, 17);
    g.setColour(juce::Colour(highlighted ? 0xff1f1811 : 0xff100d0a));
    g.fillRoundedRectangle(bezel.reduced(2), 15);
    g.setColour(juce::Colours::black);
    g.fillRoundedRectangle(bezel.withSizeKeepingCentre(72, 15), 7);
    const auto pivot = juce::Point<float>(x, 67);
    const auto tip = pivot.translated(on ? 24.0f : -24.0f, pressed ? 1.0f : 0.0f);
    auto cap = juce::Rectangle<float>(19, 19).withCentre(tip);
    g.setColour(juce::Colour(0xff625345));
    g.fillEllipse(juce::Rectangle<float>(25, 25).withCentre(pivot));
    g.setColour(juce::Colour(0xff17120f));
    g.fillEllipse(juce::Rectangle<float>(20, 20).withCentre(pivot));
    g.setColour(juce::Colour(0xff918075));
    g.drawLine({ pivot, tip }, 11);
    g.setColour(juce::Colour(0xffd3c5b7));
    g.drawLine({ pivot.translated(0, -3), tip.translated(0, -3) }, 3);
    g.setGradientFill(juce::ColourGradient(juce::Colour(0xffead8c4), tip.x, cap.getY(),
                                            juce::Colour(0xff58453a), tip.x, cap.getBottom(), false));
    g.fillEllipse(cap);

    g.setFont(juce::Font(10.0f, juce::Font::bold));
    g.setColour(on ? secondary : boostAccent);
    g.drawText("OFF", 5, 92, 30, 13, juce::Justification::centred);
    g.setColour(on ? boostAccent : secondary);
    g.drawText("ON", button.getWidth() - 35, 92, 30, 13, juce::Justification::centred);
    auto display = button.getLocalBounds().removeFromBottom(25).withSizeKeepingCentre(88, 25);
    g.setColour(juce::Colour(0xff100d09));
    g.fillRoundedRectangle(display.toFloat(), 3);
    g.setColour(juce::Colour(0xff80624b));
    g.drawRoundedRectangle(display.toFloat().reduced(0.5f), 3, 1);
    g.setColour(on ? juce::Colour(0xffffc453) : secondary);
    g.setFont(juce::Font(14.0f, juce::Font::bold));
    g.drawText(on ? "ON" : "OFF", display, juce::Justification::centred);
}

static juce::PropertiesFile::Options skinPreferences()
{
    juce::PropertiesFile::Options options;
    options.applicationName = "AltaiR EQ";
    options.filenameSuffix = "settings";
    options.folderName = "AltaiR Studio";
    options.millisecondsBeforeSaving = -1;
    return options;
}

RackEditor::RackEditor(juce::AudioProcessor& processor, State& state)
    : juce::AudioProcessorEditor(processor)
{
    skinSelector.addItemList({ "Vintage", "Clean", "Modern" }, 1);
    skinSelector.setTitle("Panel skin");
    juce::PropertiesFile preferences(skinPreferences());
    skinSelector.setSelectedId(juce::jlimit(1, 3, preferences.getIntValue("skin", 1)),
                               juce::dontSendNotification);
    skinSelector.onChange = [this] {
        applySkin();
        juce::PropertiesFile preferences(skinPreferences());
        preferences.setValue("skin", skinSelector.getSelectedId());
        preferences.saveIfNeeded();
    };
    addAndMakeVisible(skinSelector);
    applySkin();
    setSize(1220, 248);
    setResizable(false, false);
    setLookAndFeel(&rackLook);

    configureSlider(frequency, trimAccent, "LF Frequency");
    configureSlider(hfFrequency, boostAccent, "HF Boost Frequency");
    configureSlider(hfAttenFrequency, attenAccent, "HF Attenuation Frequency");

    configureSlider(boost, boostAccent, "LF Boost, 0 to 10");

    configureSlider(atten, attenAccent, "LF Attenuation, 0 to 10");

    configureSlider(hfBoost, boostAccent, "HF Boost");
    configureSlider(hfBandwidth, boostAccent, "HF Bandwidth");
    configureSlider(hfAtten, attenAccent, "HF Attenuation");
    hfBandwidth.getProperties().set("bandwidth", true);
    configureSlider(trim, trimAccent, "Output Trim, minus 12 to plus 12 decibels");

    eqIn.setName("EQ In");
    eqIn.setTitle("EQ In");
    eqIn.setDescription("Enables both equalizer sections. Host bypass is separate.");
    eqIn.setTooltip("EQ In controls the equalizer section. Host bypass is separate.");

    for (auto* slider : { &frequency, &boost, &atten, &hfFrequency, &hfBoost,
                          &hfBandwidth, &hfAttenFrequency, &hfAtten, &trim })
        addAndMakeVisible(*slider);
    addAndMakeVisible(eqIn);

    frequencyAttachment = std::make_unique<State::SliderAttachment>(state, "lfFrequency", frequency);
    boostAttachment = std::make_unique<State::SliderAttachment>(state, "lfBoost", boost);
    attenAttachment = std::make_unique<State::SliderAttachment>(state, "lfAtten", atten);
    hfFrequencyAttachment = std::make_unique<State::SliderAttachment>(state, "hfBoostFreq", hfFrequency);
    hfBoostAttachment = std::make_unique<State::SliderAttachment>(state, "hfBoost", hfBoost);
    hfBandwidthAttachment = std::make_unique<State::SliderAttachment>(state, "hfBandwidth", hfBandwidth);
    hfAttenFrequencyAttachment = std::make_unique<State::SliderAttachment>(state, "hfAttenFreq", hfAttenFrequency);
    hfAttenAttachment = std::make_unique<State::SliderAttachment>(state, "hfAtten", hfAtten);
    trimAttachment = std::make_unique<State::SliderAttachment>(state, "outputTrim", trim);
    eqInAttachment = std::make_unique<State::ButtonAttachment>(state, "eqIn", eqIn);
    // Attachments supply the ranges and reset values. The panel supplies the
    // units and accepts frequency labels directly when editing the readouts.
    configureFrequency(frequency, std::array { 20, 30, 60, 100 }, " Hz");
    configureFrequency(hfFrequency, std::array { 3, 4, 5, 8, 10, 12, 16 }, " kHz");
    configureFrequency(hfAttenFrequency, std::array { 5, 10, 20 }, " kHz");
    trim.textFromValueFunction = [](double value) {
        return juce::String(value >= 0.0 ? "+" : "") + juce::String(value, 1) + " dB";
    };
    trim.updateText();
}

RackEditor::~RackEditor()
{
    setLookAndFeel(nullptr);
    for (auto* slider : { &frequency, &boost, &atten, &hfFrequency, &hfBoost,
                          &hfBandwidth, &hfAttenFrequency, &hfAtten, &trim })
        slider->setLookAndFeel(nullptr);
    eqIn.setLookAndFeel(nullptr);
}

void RackEditor::configureSlider(juce::Slider& slider, juce::Colour accent, const juce::String& description)
{
    slider.setSliderStyle(juce::Slider::RotaryHorizontalVerticalDrag);
    slider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 88, 25);
    slider.setRotaryParameters(juce::MathConstants<float>::pi * 1.25f,
                               juce::MathConstants<float>::pi * 2.75f, true);
    slider.setLookAndFeel(&rackLook);
    slider.setColour(juce::Slider::rotarySliderFillColourId, accent);
    slider.setColour(juce::Slider::rotarySliderOutlineColourId, juce::Colour(0xff414853));
    slider.setColour(juce::Slider::textBoxBackgroundColourId, juce::Colour(0xff100d09));
    slider.setColour(juce::Slider::textBoxOutlineColourId, juce::Colour(0xff80624b));
    slider.setColour(juce::Slider::textBoxTextColourId, juce::Colour(0xffffc453));
    slider.setColour(juce::Slider::textBoxHighlightColourId, juce::Colour(0xff3b4655));
    slider.setTextBoxIsEditable(true);
    slider.setTitle(description);
    slider.setDescription(description);
    slider.setTooltip(description);
}


void RackEditor::applySkin()
{
    using namespace AltairAssets;
    const auto id = skinSelector.getSelectedId();
    const auto* data = id == 2 ? approvedclean_png : id == 3 ? approvedmodern_png : approvedvintage_png;
    const auto size = id == 2 ? approvedclean_pngSize : id == 3 ? approvedmodern_pngSize : approvedvintage_pngSize;
    approvedArtwork = juce::ImageCache::getFromMemory(data, size);
    rackLook.setApprovedArtwork(approvedArtwork);
    repaint();
}

void RackEditor::paint(juce::Graphics& g)
{
    const auto panel = getLocalBounds().toFloat();
    const auto modern = skinSelector.getSelectedId() == 3;
    const auto clean = skinSelector.getSelectedId() == 2;
    const bool vintage = !modern && !clean;
    juce::ColourGradient powderCoat(juce::Colour(0xff45403a), 0, 30,
                                     juce::Colour(0xff25221f), 0, panel.getBottom(), false);
    g.setGradientFill(powderCoat);
    g.fillRoundedRectangle(panel.reduced(1.0f), 9.0f);
    g.setColour(juce::Colour(0xff7d6651));
    g.drawRoundedRectangle(panel.reduced(1.5f), 9.0f, 1.0f);

    if (approvedArtwork.isValid())
    {
        // Only fixed details are sampled from the approved reference. Every
        // value, lit marker and moving part below is drawn by a live control.
        for (int row = 40; row < 232; row += 24)
            for (int col = 48; col < 1172; col += 140)
                g.drawImage(approvedArtwork, col, row, 140, 24,
                            460 + ((col / 140 + row / 24) % 4) * 260, 162, 250, 42);
        const int headerY = vintage ? 143 : 147;
        g.drawImage(approvedArtwork, 0, 0, 1050, 40, 0, headerY, 1870, 70);
        g.drawImage(approvedArtwork, 1050, 0, 170, 40, 1530, headerY, 303, 70);
        if (modern)
        {
            g.setColour(juce::Colour(0xff181b1e));
            g.fillRect(48, 40, 1124, 192);
            g.fillRect(48, 232, 1124, 16);
        }
        g.drawImage(approvedArtwork, 0, 40, 48, 208, 0, 215, 84, 364);
        g.drawImage(approvedArtwork, 1172, 40, 48, 208, 2088, 215, 84, 364);
        if (!modern)
            g.drawImage(approvedArtwork, 48, 232, 1124, 16, 86, 553, 2000, 26);
    }

    const juce::Rectangle<float> versionBadge { 1089.0f, 11.0f, 57.0f, 19.0f };
    g.setColour(juce::Colour(0xff181411));
    g.fillRoundedRectangle(versionBadge, 4.0f);
    g.setColour(label);
    g.setFont(juce::Font(12.0f, juce::Font::bold));
    g.drawFittedText("v" JucePlugin_VersionString, versionBadge.toNearestInt(),
                     juce::Justification::centred, 1);

    const auto section = [&](const char* title, int x, int width) {
        auto box = juce::Rectangle<float>(float(x), 42, float(width), 191);
        g.setColour(juce::Colour(0xff181512));
        g.drawRoundedRectangle(box.translated(0, 1.0f), 10.0f, 2.0f);
        g.setColour(vintage ? juce::Colour(0xffa28a73) : juce::Colour(0xff92999f));
        g.drawRoundedRectangle(box, 10.0f, 1.2f);
        g.setColour(juce::Colour(0xff211c18));
        const auto titleWidth = juce::String(title) == "MASTER" ? 66 : 34;
        g.fillRect(x + 4, 40, titleWidth, 17);
        g.setColour(label);
        g.setFont(juce::Font(12.0f, juce::Font::bold));
        g.drawFittedText(title, x + 9, 41, titleWidth - 10, 15, juce::Justification::centredLeft, 1);
    };
    section("LF", 54, 329);
    section("HF", 387, 558);
    section("MASTER", 949, 217);

    const auto heading = [&](const char* title, int x, juce::Colour colour) {
        g.setColour(colour);
        g.setFont(juce::Font(12.0f, juce::Font::bold));
        g.drawFittedText(title, x - 53, 58, 106, 18, juce::Justification::centred, 1);
    };
    heading("LF FREQ", 120, label);
    heading("LF BOOST", 225, boostAccent);
    heading("LF ATTEN", 331, attenAccent);
    heading("HF BOOST FREQ", 447, boostAccent);
    heading("HF BOOST", 562, boostAccent);
    heading("HF BANDWIDTH", 668, boostAccent);
    heading("HF ATTEN FREQ", 779, attenAccent);
    heading("HF ATTEN", 887, attenAccent);
    heading("OUTPUT TRIM", 1005, label);
    heading("EQ IN", 1110, label);
}

void RackEditor::resized()
{
    skinSelector.setBounds(963, 9, 107, 23);
    constexpr int centres[] { 120, 225, 331, 447, 562, 668, 779, 887, 1005 };
    juce::Slider* controls[] { &frequency, &boost, &atten, &hfFrequency, &hfBoost,
                                &hfBandwidth, &hfAttenFrequency, &hfAtten, &trim };
    for (std::size_t i = 0; i < std::size(controls); ++i)
        controls[i]->setBounds(centres[i] - 53, 77, 106, 145);
    eqIn.setBounds(1057, 78, 106, 144);
}
