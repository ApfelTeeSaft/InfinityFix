#pragma once

#include <cstdint>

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
}
