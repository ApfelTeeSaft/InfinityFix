#pragma once

#include <array>
#include <cstdint>

namespace FpsOverlay
{
constexpr int Width = 104;
constexpr int Height = 22;
constexpr int Margin = 8;
constexpr std::uint32_t Background = 0xff161616;
constexpr std::uint32_t Foreground = 0xffeeeeee;

struct Counter
{
    std::uint64_t start = 0;
    unsigned frames = 0;
    unsigned value = 0;
    bool active = false;

    void enable(bool enabled)
    {
        if (active == enabled)
            return;
        *this = {};
        active = enabled;
    }

    void presented(std::uint64_t now)
    {
        if (!active)
            return;
        if (!start)
        {
            start = now;
            return;
        }
        ++frames;
        const auto elapsed = now - start;
        if (elapsed < 500)
            return;
        const auto fps = (static_cast<std::uint64_t>(frames) * 1000 + elapsed / 2) / elapsed;
        value = static_cast<unsigned>(fps > 9999 ? 9999 : fps);
        start = now;
        frames = 0;
    }
};

constexpr std::array<std::uint8_t, 7> glyph(char ch)
{
    switch (ch)
    {
    case '0': return {14, 17, 19, 21, 25, 17, 14};
    case '1': return {4, 12, 4, 4, 4, 4, 14};
    case '2': return {14, 17, 1, 2, 4, 8, 31};
    case '3': return {30, 1, 1, 14, 1, 1, 30};
    case '4': return {2, 6, 10, 18, 31, 2, 2};
    case '5': return {31, 16, 16, 30, 1, 1, 30};
    case '6': return {14, 16, 16, 30, 17, 17, 14};
    case '7': return {31, 1, 2, 4, 8, 8, 8};
    case '8': return {14, 17, 17, 14, 17, 17, 14};
    case '9': return {14, 17, 17, 15, 1, 1, 14};
    case 'F': return {31, 16, 16, 30, 16, 16, 16};
    case 'P': return {30, 17, 17, 30, 16, 16, 16};
    case 'S': return {15, 16, 16, 14, 1, 1, 30};
    case '-': return {0, 0, 0, 31, 0, 0, 0};
    default: return {};
    }
}

inline std::array<std::uint32_t, Width * Height> bitmap(unsigned fps)
{
    std::array<std::uint32_t, Width * Height> pixels;
    pixels.fill(Background);
    char text[8] = {'F', 'P', 'S', ' ', ' ', ' ', ' ', ' '};
    if (!fps)
    {
        text[4] = '-';
        text[5] = '-';
    }
    else
    {
        if (fps > 9999)
            fps = 9999;
        for (int i = 7; i >= 4; --i)
        {
            text[i] = static_cast<char>('0' + fps % 10);
            fps /= 10;
            if (!fps)
                break;
        }
    }
    for (int i = 0; i < 8; ++i)
    {
        const auto rows = glyph(text[i]);
        for (int y = 0; y < 7; ++y)
            for (int x = 0; x < 5; ++x)
                if (rows[y] & (1u << (4 - x)))
                    for (int dy = 0; dy < 2; ++dy)
                        for (int dx = 0; dx < 2; ++dx)
                            pixels[(4 + 2 * y + dy) * Width + 4 + 12 * i + 2 * x + dx] = Foreground;
    }
    return pixels;
}
}
