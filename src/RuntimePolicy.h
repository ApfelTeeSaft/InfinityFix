#pragma once

#include <cstdint>
#include <cmath>
#include <cstring>

namespace RuntimePolicy
{
constexpr bool CanSkipLogo(bool nativeSkip, bool active, bool requested, std::uint64_t elapsed,
                           std::uint64_t minimum, std::uint32_t currentFrame, std::uint32_t totalFrames)
{
    return !nativeSkip && active && !requested && elapsed >= minimum && currentFrame >= 3 && currentFrame < totalFrames;
}

struct DesktopDimensions
{
    std::uint32_t width;
    std::uint32_t height;
};

constexpr DesktopDimensions DesktopSize(bool borderless, std::uint32_t width, std::uint32_t height,
                                        std::uint32_t availableWidth, std::uint32_t availableHeight)
{
    if (!availableWidth || !availableHeight)
        return {0, 0};
    if (borderless)
        return {availableWidth, availableHeight};
    if (width < 640 || width > 16384 || height < 480 || height > 16384)
    {
        width = 1280;
        height = 720;
    }
    if (width <= availableWidth && height <= availableHeight)
        return {width, height};
    if (static_cast<std::uint64_t>(width) * availableHeight > static_cast<std::uint64_t>(height) * availableWidth)
    {
        height = static_cast<std::uint32_t>(static_cast<std::uint64_t>(height) * availableWidth / width);
        width = availableWidth;
    }
    else
    {
        width = static_cast<std::uint32_t>(static_cast<std::uint64_t>(width) * availableHeight / height);
        height = availableHeight;
    }
    return {width ? width : 1, height ? height : 1};
}
constexpr int ValidFovOffset(int value)
{
    return value >= -10 && value <= 20 && value % 5 == 0 ? value : 0;
}

constexpr float AdjustedFov(float nativeAngle, int offset)
{
    offset = ValidFovOffset(offset);
    if (!offset || !(nativeAngle >= 20.0f && nativeAngle <= 140.0f))
        return nativeAngle;
    const float adjusted = nativeAngle + static_cast<float>(offset);
    return adjusted < 20.0f ? 20.0f : adjusted > 140.0f ? 140.0f : adjusted;
}

constexpr int ValidHudScale(int value)
{
    return value == 75 || value == 80 || value == 90 || value == 100 ? value : 100;
}

constexpr int ValidHudInset(int value)
{
    return value == 5 || value == 10 ? value : 0;
}

struct MovieViewport
{
    std::uint32_t bufferWidth, bufferHeight;
    std::int32_t left, top, width, height;
    std::int32_t scissorLeft, scissorTop, scissorWidth, scissorHeight;
    std::uint32_t flags;
    float scale, aspect;
};

static_assert(sizeof(MovieViewport) == 52);

constexpr bool FitHudViewport(MovieViewport &v, bool center, int scale, int inset)
{
    if (v.flags || v.left < 0 || v.top < 0 || v.width <= 0 || v.height <= 0 ||
        !(v.scale >= 0.01f && v.scale <= 16.0f) || v.bufferWidth > 16384 || v.bufferHeight > 16384 ||
        v.width > static_cast<int>(v.bufferWidth) || v.height > static_cast<int>(v.bufferHeight))
        return false;
    const int horizontal = static_cast<int>(v.bufferWidth) - v.width;
    const int vertical = static_cast<int>(v.bufferHeight) - v.height;
    if (v.left != horizontal / 2 || v.top != vertical / 2 ||
        (horizontal && vertical) || (horizontal && v.width < static_cast<int>(v.bufferWidth) / 2) ||
        (vertical && v.height < static_cast<int>(v.bufferHeight) / 2))
        return false;
    if ((horizontal || vertical) && (v.width * 9 - v.height * 16 < -16 || v.width * 9 - v.height * 16 > 16))
        return false;
    const bool noScissor = !v.scissorLeft && !v.scissorTop && !v.scissorWidth && !v.scissorHeight;
    const bool fullScissor = !v.scissorLeft && !v.scissorTop &&
        v.scissorWidth == static_cast<int>(v.bufferWidth) && v.scissorHeight == static_cast<int>(v.bufferHeight);
    const bool nativeScissor = v.scissorLeft == v.left && v.scissorTop == v.top &&
        v.scissorWidth == v.width && v.scissorHeight == v.height;
    if (!noScissor && !fullScissor && !nativeScissor)
        return false;
    scale = ValidHudScale(scale);
    inset = ValidHudInset(inset);
    int w = v.width, h = v.height;
    if (center)
    {
        if (w * 9 > h * 16)
            w = h * 16 / 9;
        else if (w * 9 < h * 16)
            h = w * 9 / 16;
    }
    const int fittedHeight = h;
    w = w * scale / 100 * (100 - 2 * inset) / 100;
    h = h * scale / 100 * (100 - 2 * inset) / 100;
    if (w < 320 || h < 180 || (w == v.width && h == v.height))
        return false;
    const float adjustedScale = v.scale * static_cast<float>(fittedHeight) / h;
    if (!(adjustedScale <= 16.0f))
        return false;
    v.scale = adjustedScale;
    v.left += (v.width - w) / 2;
    v.top += (v.height - h) / 2;
    v.width = w;
    v.height = h;
    if (nativeScissor && !fullScissor)
    {
        v.scissorLeft = v.left;
        v.scissorTop = v.top;
        v.scissorWidth = w;
        v.scissorHeight = h;
    }
    return true;
}

inline bool SameViewport(const MovieViewport &a, const MovieViewport &b)
{
    return !std::memcmp(&a, &b, sizeof(a));
}

struct HudViewportState
{
    MovieViewport original{}, applied{};
    bool active = false;

    MovieViewport update(const MovieViewport &viewport, bool center, int scale, int inset)
    {
        if (!active || !SameViewport(viewport, applied))
            original = viewport;
        auto adjusted = original;
        active = FitHudViewport(adjusted, center, scale, inset);
        applied = adjusted;
        return adjusted;
    }
};

inline bool FitMovieQuad(float *vertices, std::uint32_t width, std::uint32_t height)
{
    if (!vertices || width < 640 || height < 480 || width > 16384 || height > 16384)
        return false;
    const float y = vertices[1];
    if (y != 1.0f && y != 0.75f)
        return false;
    constexpr float xs[] = {-1.0f, 1.0f, 1.0f, -1.0f};
    constexpr float ys[] = {1.0f, 1.0f, -1.0f, -1.0f};
    for (int i = 0; i < 4; ++i)
    {
        const float *v = vertices + i * 12;
        if (v[0] != xs[i] || v[1] != ys[i] * y || v[2] != 0.0f || v[3] != 1.0f)
            return false;
    }
    const float ratio = static_cast<float>(width) / height;
    constexpr float reference = 16.0f / 9.0f;
    const float xFit = ratio > reference ? reference / ratio : 1.0f;
    const float yFit = ratio < reference ? ratio / reference : 1.0f;
    if (std::abs(xFit - 1.0f) < 0.001f && std::abs(yFit - y) < 0.001f)
        return false;
    for (int i = 0; i < 4; ++i)
    {
        vertices[i * 12] = xs[i] * xFit;
        vertices[i * 12 + 1] = ys[i] * yFit;
    }
    return true;
}

inline float HorizontalFov(float angle, std::uint32_t width, std::uint32_t height)
{
    if (!(angle >= 20.0f && angle <= 140.0f) || width < 640 || height < 480 || width > 16384 || height > 16384)
        return angle;
    const double ratio = static_cast<double>(width) / height / (16.0 / 9.0);
    if (std::abs(ratio - 1.0) < 0.001)
        return angle;
    constexpr double radians = 3.14159265358979323846 / 180.0;
    const auto result = static_cast<float>(2.0 * std::atan(std::tan(angle * radians / 2.0) * ratio) / radians);
    return result < 20.0f ? 20.0f : result > 140.0f ? 140.0f : result;
}

constexpr int EffectiveCap(int foregroundCap, int backgroundCap, bool foreground)
{
    return foreground || !backgroundCap ? foregroundCap :
           !foregroundCap || backgroundCap < foregroundCap ? backgroundCap : foregroundCap;
}

constexpr std::int64_t FrameDeadline(std::int64_t previous, std::int64_t now, std::int64_t period)
{
    if (!previous || period <= 0 || now < previous - period)
        return now;
    const auto target = previous + period;
    return now > target + period / 4 ? now : target;
}

constexpr std::int64_t FrameAnchor(std::int64_t target, std::int64_t actual, std::int64_t period)
{
    return actual > target + period / 4 ? actual : target;
}

}
