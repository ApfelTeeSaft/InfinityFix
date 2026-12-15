#include "RuntimePolicy.h"
#include "FpsOverlay.h"
#include <cassert>

using RuntimePolicy::CanSkipLogo;
static_assert(!CanSkipLogo(false, false, false, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(true, true, false, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, true, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, false, 999, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 0, 0));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 1, 100));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 2, 100));
static_assert(CanSkipLogo(false, true, false, 1000, 1000, 3, 100));
static_assert(CanSkipLogo(false, true, false, 2000, 2000, 60, 100));
static_assert(!CanSkipLogo(false, true, false, 2000, 2000, 100, 100));
static_assert(!CanSkipLogo(false, true, false, 2000, 2000, 101, 100));

using RuntimePolicy::DesktopSize;
static_assert(DesktopSize(true, 1280, 720, 3440, 1440).width == 3440);
static_assert(DesktopSize(true, 1280, 720, 3440, 1440).height == 1440);
static_assert(DesktopSize(false, 1280, 720, 1900, 1000).width == 1280);
static_assert(DesktopSize(false, 1280, 720, 1900, 1000).height == 720);
static_assert(DesktopSize(false, 2560, 1440, 1900, 1000).width == 1777);
static_assert(DesktopSize(false, 2560, 1440, 1900, 1000).height == 1000);
static_assert(DesktopSize(false, 2560, 1440, 1600, 1200).width == 1600);
static_assert(DesktopSize(false, 2560, 1440, 1600, 1200).height == 900);
static_assert(DesktopSize(false, 0, 0, 1920, 1080).width == 1280);
static_assert(DesktopSize(false, 0, 0, 1920, 1080).height == 720);
static_assert(DesktopSize(false, 1280, 720, 0, 0).width == 0);

using RuntimePolicy::EffectiveCap;
static_assert(EffectiveCap(0, 30, true) == 0);
static_assert(EffectiveCap(0, 30, false) == 30);
static_assert(EffectiveCap(30, 60, false) == 30);
static_assert(EffectiveCap(120, 30, false) == 30);
using RuntimePolicy::FrameDeadline;
using RuntimePolicy::FrameAnchor;
static_assert(FrameDeadline(0, 1000, 100) == 1000);
static_assert(FrameDeadline(1000, 1010, 100) == 1100);
static_assert(FrameDeadline(1000, 1110, 100) == 1100);
static_assert(FrameDeadline(1000, 1130, 100) == 1130);
static_assert(FrameAnchor(1100, 1110, 100) == 1100);
static_assert(FrameAnchor(1100, 1200, 100) == 1200);

using RuntimePolicy::AdjustedFov;
using RuntimePolicy::ValidFovOffset;
static_assert(ValidFovOffset(20) == 20);
static_assert(ValidFovOffset(-10) == -10);
static_assert(ValidFovOffset(21) == 0);
static_assert(ValidFovOffset(3) == 0);
static_assert(AdjustedFov(65.0f, 0) == 65.0f);
static_assert(AdjustedFov(58.0f, 10) == 68.0f);
static_assert(AdjustedFov(25.0f, -10) == 20.0f);
static_assert(AdjustedFov(130.0f, 20) == 140.0f);
static_assert(AdjustedFov(5.0f, 20) == 5.0f);

using RuntimePolicy::FitHudViewport;
using RuntimePolicy::MovieViewport;
using RuntimePolicy::HorizontalFov;

constexpr MovieViewport fullViewport(int w, int h)
{
    return {static_cast<std::uint32_t>(w), static_cast<std::uint32_t>(h), 0, 0, w, h,
            0, 0, 0, 0, 0, 1.0f, 1.0f};
}

int main()
{
    assert(CanSkipLogo(false, true, false, 0, 0, 3, 100));
    assert(HorizontalFov(90.0f, 1920, 1080) == 90.0f);
    assert(std::abs(HorizontalFov(90.0f, 5120, 1440) - 126.8699f) < 0.001f);
    assert(HorizontalFov(90.0f, 1920, 1200) < 90.0f);
    assert(HorizontalFov(90.0f, 0, 0) == 90.0f);
    assert(HorizontalFov(5.0f, 3440, 1440) == 5.0f);
    assert(HorizontalFov(140.0f, 5120, 1440) == 140.0f);

    auto hud = fullViewport(3440, 1440);
    assert(!FitHudViewport(hud, false, 100, 0));
    assert(FitHudViewport(hud, true, 100, 0));
    assert(hud.left == 440 && hud.top == 0 && hud.width == 2560 && hud.height == 1440);
    assert(hud.bufferWidth == 3440 && hud.bufferHeight == 1440);
    auto letterbox = hud;
    assert(FitHudViewport(letterbox, true, 80, 5));
    assert(letterbox.left > hud.left && letterbox.top > hud.top);
    hud = fullViewport(1920, 1080);
    assert(FitHudViewport(hud, false, 80, 5));
    assert(hud.width == 1382 && hud.height == 777 && hud.left == 269 && hud.top == 151);
    assert(std::abs(hud.scale - 1080.0f / 777.0f) < 0.001f);
    hud = fullViewport(1920, 1200);
    assert(FitHudViewport(hud, true, 100, 0));
    assert(hud.width == 1920 && hud.height == 1080 && hud.top == 60);
    hud = fullViewport(5120, 1440);
    assert(FitHudViewport(hud, true, 100, 0));
    assert(hud.width == 2560 && hud.left == 1280);
    hud = fullViewport(1920, 1080);
    hud.width = 960;
    assert(!FitHudViewport(hud, true, 80, 5));
    hud = fullViewport(1920, 1080);
    hud.flags = 1;
    assert(!FitHudViewport(hud, true, 80, 5));
    hud = fullViewport(1920, 1080);
    hud.scissorWidth = 100;
    assert(!FitHudViewport(hud, true, 80, 5));
    hud = fullViewport(1920, 1080);
    assert(!FitHudViewport(hud, false, 110, 30));
    auto native = fullViewport(1920, 1080);
    native.scale = 720.0f / 1080.0f;
    auto reduced = native;
    assert(FitHudViewport(reduced, false, 75, 0));
    assert(reduced.width == 1440 && reduced.height == 810);
    assert(std::abs(reduced.height * reduced.scale - native.height * native.scale) < 0.001f);
    auto restored = native;
    assert(!FitHudViewport(restored, false, 100, 0));
    assert(restored.width == native.width && restored.scale == native.scale);

    RuntimePolicy::HudViewportState hudState;
    auto first = hudState.update(native, false, 75, 0);
    assert(RuntimePolicy::SameViewport(first, reduced));
    for (int i = 0; i < 10; ++i)
        assert(RuntimePolicy::SameViewport(hudState.update(first, false, 75, 0), first));
    auto second = hudState.update(first, false, 80, 5);
    assert(second.width == 1382 && second.height == 777);
    assert(RuntimePolicy::SameViewport(hudState.update(second, false, 100, 0), native));
    const auto resized = fullViewport(2560, 1440);
    auto third = hudState.update(resized, false, 90, 0);
    assert(third.width == 2304 && third.height == 1296);
    assert(RuntimePolicy::SameViewport(hudState.update(third, false, 100, 0), resized));

    FpsOverlay::Counter counter;
    counter.enable(true);
    for (unsigned i = 0; i <= 30; ++i)
        counter.presented(1000 + i * 1000 / 60);
    assert(counter.value == 60);
    counter.enable(false);
    assert(!counter.active && counter.value == 0);
    counter.presented(2500);
    assert(counter.value == 0);
    counter.enable(true);
    counter.presented(3000);
    counter.presented(3500);
    assert(counter.value == 2);
    const auto pixels = FpsOverlay::bitmap(144);
    assert(pixels[0] == FpsOverlay::Background);
    unsigned visible = 0;
    for (auto pixel : pixels)
    {
        assert(pixel == FpsOverlay::Background || pixel == FpsOverlay::Foreground);
        visible += pixel == FpsOverlay::Foreground;
    }
    assert(visible > 0);
    assert(pixels != FpsOverlay::bitmap(60));
    assert(FpsOverlay::bitmap(10000) == FpsOverlay::bitmap(9999));
    float quad[48]{};
    for (int i = 0; i < 4; ++i)
    {
        quad[i * 12] = i == 0 || i == 3 ? -1.0f : 1.0f;
        quad[i * 12 + 1] = i < 2 ? 1.0f : -1.0f;
        quad[i * 12 + 3] = 1.0f;
        quad[i * 12 + 4] = 0.125f;
    }
    assert(!RuntimePolicy::FitMovieQuad(quad, 1920, 1080));
    assert(RuntimePolicy::FitMovieQuad(quad, 5120, 1440));
    assert(quad[0] == -0.5f && quad[12] == 0.5f && quad[1] == 1.0f && quad[4] == 0.125f);
    assert(!RuntimePolicy::FitMovieQuad(quad, 1920, 1080));
    for (int i = 0; i < 4; ++i)
    {
        quad[i * 12] = i == 0 || i == 3 ? -1.0f : 1.0f;
        quad[i * 12 + 1] = i < 2 ? 1.0f : -1.0f;
    }
    assert(RuntimePolicy::FitMovieQuad(quad, 1920, 1200));
    assert(std::abs(quad[1] - 0.9f) < 0.001f);

}
