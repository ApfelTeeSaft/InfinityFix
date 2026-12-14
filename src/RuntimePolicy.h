#pragma once

#include <cstdint>

namespace RuntimePolicy
{
constexpr bool CanSkipLogo(bool nativeSkip, bool active, bool requested, std::uint64_t elapsed,
                           std::uint64_t minimum, std::uint32_t startFrame, std::uint32_t currentFrame)
{
    return !nativeSkip && active && !requested && elapsed >= minimum && startFrame != currentFrame;
}
}
