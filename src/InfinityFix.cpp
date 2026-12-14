#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "Controllers.h"
#include "NativeMenu.h"
#include "QualityOfLife.h"
#include <shellapi.h>
#include <d3d9.h>
#include <d3d11.h>
#include <dxgi.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwchar>
#include <filesystem>
#include <iterator>
#include <mutex>
#include <set>
#include <string>
#include <utility>
#include <vector>

static_assert(sizeof(void *) == 4, "Disney Infinity Gold Edition is x86");

namespace
{
using U32 = std::uint32_t;

struct Mode
{
    U32 w, h;
};
enum class Window
{
    Native,
    Windowed,
    Borderless,
    Exclusive
};

struct Settings
{
    bool expand = true, dpi = false;
    int fps = 0, vsync = -1, backgroundFPS = 0;
    int monitor = 0, refresh = 0, anisotropy = 0;
    bool counter = false, skipLogos = false;
    U32 width = 0, height = 0;
    Window window = Window::Native;
} cfg;

std::wstring ini, logfile;
std::mutex logLock, hookLock;
std::array<Mode, 1024> modes{};
std::vector<std::pair<void **, void *>> hooks;
BYTE *base = nullptr;

void log(const char *msg)
{
    std::lock_guard<std::mutex> l(logLock);
    FILE *f = nullptr;
    if (!_wfopen_s(&f, logfile.c_str(), L"a") && f)
    {
        std::fprintf(f, "%s\n", msg);
        std::fclose(f);
    }
}

void logMode(const char *text, const D3DPRESENT_PARAMETERS &p)
{
    char buf[192];
    std::snprintf(buf, sizeof(buf), "%s: %ux%u windowed=%d interval=0x%08x", text, p.BackBufferWidth,
                  p.BackBufferHeight, p.Windowed, p.PresentationInterval);
    log(buf);
}

int readInt(const wchar_t *key, int def)
{
    return static_cast<int>(GetPrivateProfileIntW(L"Graphics", key, def, ini.c_str()));
}

void readConfig()
{
    wchar_t path[32768]{};
    GetModuleFileNameW(nullptr, path, static_cast<DWORD>(std::size(path)));
    auto dir = std::filesystem::path(path).parent_path();
    ini = (dir / L"InfinityFix.ini").wstring();
    logfile = (dir / L"InfinityFix.log").wstring();
    cfg.expand = readInt(L"ExpandResolutions", 1) != 0;
    cfg.dpi = readInt(L"DPIAware", 0) != 0;
    cfg.fps = readInt(L"FPSLimit", 0);
    if (cfg.fps != 30 && cfg.fps != 60 && cfg.fps != 120 && cfg.fps != 144 && cfg.fps != 165 && cfg.fps != 240)
        cfg.fps = 0;
    cfg.backgroundFPS = readInt(L"BackgroundFPS", 0);
    if (cfg.backgroundFPS != 15 && cfg.backgroundFPS != 30 && cfg.backgroundFPS != 60)
        cfg.backgroundFPS = 0;
    cfg.counter = readInt(L"FPSCounter", 0) != 0;
    cfg.skipLogos = readInt(L"SkipStartupLogos", 0) != 0;
    cfg.monitor = std::clamp(readInt(L"Monitor", 0), 0, 32);
    cfg.refresh = std::clamp(readInt(L"RefreshRate", 0), 0, 480);
    cfg.anisotropy = readInt(L"Anisotropy", 0);
    if (cfg.anisotropy != 2 && cfg.anisotropy != 4 && cfg.anisotropy != 8 && cfg.anisotropy != 16)
        cfg.anisotropy = 0;
    cfg.vsync = readInt(L"VSync", -1);
    if (cfg.vsync != 0 && cfg.vsync != 1)
        cfg.vsync = -1;
    int w = readInt(L"Width", 0), h = readInt(L"Height", 0);
    if (w >= 640 && h >= 480 && w <= 16384 && h <= 16384)
    {
        cfg.width = w;
        cfg.height = h;
    }
    wchar_t m[32]{};
    GetPrivateProfileStringW(L"Graphics", L"WindowMode", L"Native", m, 32, ini.c_str());
    if (!_wcsicmp(m, L"Windowed"))
        cfg.window = Window::Windowed;
    else if (!_wcsicmp(m, L"Borderless"))
        cfg.window = Window::Borderless;
    else if (!_wcsicmp(m, L"Exclusive"))
        cfg.window = Window::Exclusive;
}

bool writeMemory(void *dst, const void *src, size_t len)
{
    DWORD old = 0, tmp = 0;
    if (!VirtualProtect(dst, len, PAGE_EXECUTE_READWRITE, &old))
        return false;
    std::memcpy(dst, src, len);
    FlushInstructionCache(GetCurrentProcess(), dst, len);
    VirtualProtect(dst, len, old, &tmp);
    return true;
}

U32 read32(U32 rva)
{
    U32 n;
    std::memcpy(&n, base + rva, 4);
    return n;
}

bool write32(U32 rva, U32 value)
{
    return writeMemory(base + rva, &value, 4);
}

struct LogoCase
{
    U32 entry;
    U32 next;
    U32 logo;
    U32 constant;
    BYTE nameOffset;
    BYTE nameOpcode;
};

void skipStartupLogos(int edition)
{
    if (!cfg.skipLogos)
        return;
    constexpr LogoCase game1[] = {
        {0xadc654, 0xadc69a, 0x105b23c, 0, 0, 0xb8},
        {0xadc65e, 0xadc69a, 0x105b22c, 0, 0, 0xb8},
        {0xadc668, 0xadc69a, 0x105b224, 0xe806e8, 8, 0xb8}
    };
    constexpr LogoCase game2[] = {
        {0xc8de21, 0xc8de5c, 0x12ff8b8, 0, 0, 0xb8},
        {0xc8de28, 0xc8de5c, 0x12ff8a8, 0, 0, 0xb8},
        {0xc8de2f, 0xc8de5c, 0x12ff89c, 0, 0, 0xb8}
    };
    constexpr LogoCase game3[] = {
        {0xf8d6dd, 0xf8d789, 0x19a67a8, 0x1724124, 12, 0xbe},
        {0xf8d6f0, 0xf8d789, 0x19a67a0, 0x17245b0, 12, 0xbe},
        {0xf8d703, 0xf8d789, 0x19a6790, 0x1724124, 12, 0xbe},
        {0xf8d73c, 0xf8d789, 0x19a675c, 0x1724124, 12, 0xbe},
        {0xf8d74f, 0xf8d789, 0x19a674c, 0x1724124, 12, 0xbe}
    };
    const LogoCase *cases = edition == 1 ? game1 : edition == 2 ? game2 : game3;
    const size_t count = edition == 1 ? std::size(game1) : edition == 2 ? std::size(game2) : std::size(game3);
    const U32 image = reinterpret_cast<U32>(base);
    constexpr BYTE movss[] = {0xf3, 0x0f, 0x10, 0x05};
    const BYTE next1[] = {0xf3, 0x0f, 0x10, 0x0d};
    const BYTE next2[] = {0x46, 0x83, 0xfe, 0x03};
    const BYTE next3[] = {0x8d, 0x4c, 0x24, 0x10};
    const BYTE *continuation = edition == 1 ? next1 : edition == 2 ? next2 : next3;
    for (size_t i = 0; i < count; ++i)
    {
        const auto &c = cases[i];
        const U32 name = c.entry + c.nameOffset;
        if (base[name] != c.nameOpcode || read32(name + 1) != image + c.logo ||
            (c.constant && (std::memcmp(base + c.entry, movss, sizeof(movss)) ||
                            read32(c.entry + 4) != image + c.constant)) ||
            std::memcmp(base + c.next, continuation, 4))
        {
            log("Startup logo patch skipped: unexpected instruction");
            return;
        }
    }
    std::array<std::array<BYTE, 8>, 5> previous{};
    size_t done = 0;
    for (; done < count; ++done)
    {
        const auto &c = cases[done];
        const size_t length = c.constant ? 8 : 5;
        std::memcpy(previous[done].data(), base + c.entry, length);
        BYTE jump[] = {0xe9, 0, 0, 0, 0, 0x90, 0x90, 0x90};
        const U32 displacement = c.next - c.entry - 5;
        std::memcpy(jump + 1, &displacement, sizeof(displacement));
        if (!writeMemory(base + c.entry, jump, length))
            break;
    }
    if (done != count)
    {
        while (done)
        {
            --done;
            const auto &c = cases[done];
            writeMemory(base + c.entry, previous[done].data(), c.constant ? 8 : 5);
        }
        log("Startup logo patch rolled back");
        return;
    }
    log("Startup logo playback skipped");
}

constexpr U32 tableRva = 0x1193ebc, countRva = 0x1193a88;
constexpr U32 refs[] = {0x98ed8, 0x98ee1, 0x98f07, 0x98f12, 0xe2a0ec, 0xe2a0f2};

void extendModes(int edition)
{
    const bool game3 = edition == 3, game2 = edition == 2;
    const U32 table = game3   ? 0x1bad9f0
                      : game2 ? 0x1481b38
                              : tableRva,
              count = game3   ? 0x1bad708
                      : game2 ? 0x148170c
                              : countRva;
    constexpr U32 refs3[] = {0x459c8, 0x459d1, 0x459f7, 0x45a02};
    constexpr U32 refs2[] = {0xa56d8, 0xa56e1, 0xa5707, 0xa5712};
    const U32 *operands = game3 ? refs3 : game2 ? refs2 : refs;
    const size_t numRefs = edition != 1 ? 4 : std::size(refs);
    const size_t originalCount = edition != 1 ? 9 : 7;
    if (!cfg.expand)
        return;
    const U32 b = reinterpret_cast<U32>(base);
    if (read32(count) != originalCount)
    {
        log("Resolution patch skipped: unexpected original count");
        return;
    }
    for (size_t i = 0; i < numRefs; ++i)
        if (read32(operands[i]) != b + table + (i % 2) * 4)
        {
            log("Resolution patch skipped: unexpected relocated operand");
            return;
        }

    constexpr Mode original[] = {{1024, 576}, {1136, 640}, {1280, 720}, {1360, 768},
                                 {1366, 768}, {1600, 900}, {1920, 1080}};
    constexpr Mode original3[] = {{960, 540},  {1024, 576}, {1136, 640},  {1280, 720}, {1360, 768},
                                  {1366, 768}, {1600, 900}, {1920, 1080}, {2560, 1440}};
    if (edition != 1 && std::memcmp(base + table, original3, sizeof(original3)))
    {
        log("Sequel resolution table guard mismatch");
        return;
    }
    std::memcpy(modes.data(), edition != 1 ? original3 : original, originalCount * sizeof(Mode));
    size_t n = originalCount;
    std::set<std::pair<U32, U32>> extra;
    auto enumerate = [&](const wchar_t *device)
    {
        for (DWORD i = 0;; ++i)
        {
            DEVMODEW d{};
            d.dmSize = sizeof(d);
            if (!EnumDisplaySettingsW(device, i, &d))
                break;
            if (d.dmBitsPerPel >= 24 && d.dmPelsWidth >= 640 && d.dmPelsHeight >= 480 &&
                d.dmPelsWidth <= 16384 && d.dmPelsHeight <= 16384)
                extra.emplace(d.dmPelsWidth, d.dmPelsHeight);
        }
    };
    enumerate(nullptr);
    for (DWORD i = 0;; ++i)
    {
        DISPLAY_DEVICEW d{};
        d.cb = sizeof(d);
        if (!EnumDisplayDevicesW(nullptr, i, &d, 0))
            break;
        if ((d.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP) &&
            !(d.StateFlags & DISPLAY_DEVICE_MIRRORING_DRIVER))
            enumerate(d.DeviceName);
    }
    for (auto &x : extra)
    {
        if (n == modes.size())
            break;
        if (std::none_of(modes.begin(), modes.begin() + n,
                         [&](Mode m) { return m.w == x.first && m.h == x.second; }))
            modes[n++] = {x.first, x.second};
    }
    if (n == originalCount)
    {
        log("No additional display modes found");
        return;
    }
    size_t done = 0;
    const U32 target = reinterpret_cast<U32>(modes.data());
    for (; done < numRefs; ++done)
        if (!write32(operands[done], target + (done % 2) * 4))
            break;
    if (done != numRefs || !write32(count, static_cast<U32>(n)))
    {
        while (done)
        {
            --done;
            write32(operands[done], b + table + (done % 2) * 4);
        }
        log("Resolution patch failed; reverted operands");
        return;
    }
    char s[96];
    std::snprintf(s, sizeof(s), "Native resolution table expanded from %zu to %zu entries", originalCount, n);
    log(s);
    for (size_t i = 0; i < n; ++i)
    {
        std::snprintf(s, sizeof(s), "  mode[%zu]=%ux%u", i, modes[i].w, modes[i].h);
        log(s);
    }
}

template <typename T> T original(void *object, size_t idx)
{
    std::lock_guard<std::mutex> l(hookLock);
    void **slot = &(*reinterpret_cast<void ***>(object))[idx];
    for (auto &x : hooks)
        if (x.first == slot)
            return reinterpret_cast<T>(x.second);
    return nullptr;
}

bool hook(void *object, size_t idx, void *replacement)
{
    if (!object)
        return false;
    std::lock_guard<std::mutex> l(hookLock);
    void **slot = &(*reinterpret_cast<void ***>(object))[idx];
    for (auto &x : hooks)
        if (x.first == slot)
            return *slot == replacement;
    if (*slot == replacement)
        return false;
    hooks.emplace_back(slot, *slot);
    if (!writeMemory(slot, &replacement, sizeof(replacement)))
    {
        hooks.pop_back();
        return false;
    }
    return true;
}

#define HOOK(obj, idx, fn) hook(obj, idx, reinterpret_cast<void *>(fn))

BOOL CALLBACK collectMonitor(HMONITOR monitor, HDC, LPRECT, LPARAM data)
{
    reinterpret_cast<std::vector<HMONITOR> *>(data)->push_back(monitor);
    return TRUE;
}

HMONITOR nearest(HWND wnd)
{
    return MonitorFromWindow(wnd, MONITOR_DEFAULTTOPRIMARY);
}

HMONITOR selectedMonitor(HMONITOR fallback)
{
    if (!cfg.monitor || (cfg.window != Window::Windowed && cfg.window != Window::Borderless))
        return fallback;
    std::vector<HMONITOR> monitors;
    EnumDisplayMonitors(nullptr, nullptr, collectMonitor, reinterpret_cast<LPARAM>(&monitors));
    const size_t index = static_cast<size_t>(cfg.monitor - 1);
    return index < monitors.size() ? monitors[index] : fallback;
}

bool validRefresh(HMONITOR monitor, UINT width, UINT height, UINT refresh)
{
    if (!refresh)
        return false;
    MONITORINFOEXW info{};
    info.cbSize = sizeof(info);
    if (!GetMonitorInfoW(monitor, reinterpret_cast<MONITORINFO *>(&info)))
        return false;
    for (DWORD i = 0;; ++i)
    {
        DEVMODEW mode{};
        mode.dmSize = sizeof(mode);
        if (!EnumDisplaySettingsW(info.szDevice, i, &mode))
            return false;
        if (mode.dmPelsWidth == width && mode.dmPelsHeight == height && mode.dmDisplayFrequency == refresh &&
            mode.dmBitsPerPel >= 24)
            return true;
    }
}


RECT monitorRect(HMONITOR mon, bool work = false)
{
    MONITORINFO mi{};
    mi.cbSize = sizeof(mi);
    if (GetMonitorInfoW(mon, &mi))
        return work ? mi.rcWork : mi.rcMonitor;
    return RECT{0, 0, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN)};
}

void adjustWindow(HWND wnd, HMONITOR mon, const D3DPRESENT_PARAMETERS &p)
{
    if (!wnd || cfg.window == Window::Native || cfg.window == Window::Exclusive || !p.Windowed)
        return;
    RECT r = monitorRect(mon, cfg.window == Window::Windowed);
    LONG_PTR style = GetWindowLongPtrW(wnd, GWL_STYLE);
    if (cfg.window == Window::Borderless)
    {
        style = (style & ~static_cast<LONG_PTR>(WS_OVERLAPPEDWINDOW)) | WS_POPUP;
    }
    else
    {
        style = (style & ~static_cast<LONG_PTR>(WS_POPUP)) | WS_OVERLAPPEDWINDOW;
        RECT client{0, 0, static_cast<LONG>(p.BackBufferWidth), static_cast<LONG>(p.BackBufferHeight)};
        AdjustWindowRectEx(&client, static_cast<DWORD>(style), GetMenu(wnd) != nullptr,
                           static_cast<DWORD>(GetWindowLongPtrW(wnd, GWL_EXSTYLE)));
        LONG w = client.right - client.left, h = client.bottom - client.top;
        r.left += std::max<LONG>(0, (r.right - r.left - w) / 2);
        r.top += std::max<LONG>(0, (r.bottom - r.top - h) / 2);
        r.right = r.left + w;
        r.bottom = r.top + h;
    }
    SetWindowLongPtrW(wnd, GWL_STYLE, style);
    SetWindowPos(wnd, nullptr, r.left, r.top, r.right - r.left, r.bottom - r.top,
                 SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED);
}

bool overrideParams(D3DPRESENT_PARAMETERS &p, HMONITOR mon, D3DFORMAT desktop)
{
    bool changed = false;
    if (cfg.width && cfg.height)
    {
        p.BackBufferWidth = cfg.width;
        p.BackBufferHeight = cfg.height;
        changed = true;
    }
    if (cfg.window == Window::Windowed || cfg.window == Window::Borderless)
    {
        p.Windowed = TRUE;
        p.FullScreen_RefreshRateInHz = 0;
        changed = true;
    }
    if (cfg.window == Window::Borderless)
    {
        RECT r = monitorRect(mon);
        p.BackBufferWidth = r.right - r.left;
        p.BackBufferHeight = r.bottom - r.top;
    }
    if (cfg.window == Window::Exclusive)
    {
        if (p.Windowed)
            p.FullScreen_RefreshRateInHz = 0;
        p.Windowed = FALSE;
        if (p.BackBufferFormat == D3DFMT_UNKNOWN)
            p.BackBufferFormat = desktop;
        if (!p.BackBufferWidth || !p.BackBufferHeight)
        {
            RECT r = monitorRect(mon);
            p.BackBufferWidth = r.right - r.left;
            p.BackBufferHeight = r.bottom - r.top;
        }
        changed = true;
    }
    if (!p.Windowed && validRefresh(mon, p.BackBufferWidth, p.BackBufferHeight, cfg.refresh))
    {
        p.FullScreen_RefreshRateInHz = static_cast<UINT>(cfg.refresh);
        changed = true;
    }
    if (cfg.vsync != -1)
    {
        p.PresentationInterval = cfg.vsync ? D3DPRESENT_INTERVAL_ONE : D3DPRESENT_INTERVAL_IMMEDIATE;
        changed = true;
    }
    return changed;
}

D3DDISPLAYMODEEX exMode(const D3DPRESENT_PARAMETERS &p, const D3DDISPLAYMODEEX *old)
{
    D3DDISPLAYMODEEX m{};
    if (old)
        m = *old;
    m.Size = sizeof(m);
    m.Width = p.BackBufferWidth;
    m.Height = p.BackBufferHeight;
    m.Format = p.BackBufferFormat;
    m.RefreshRate = p.FullScreen_RefreshRateInHz;
    if (!m.RefreshRate && old && old->Width == m.Width && old->Height == m.Height)
        m.RefreshRate = old->RefreshRate;
    if (!old)
        m.ScanLineOrdering = D3DSCANLINEORDERING_PROGRESSIVE;
    return m;
}

D3DFORMAT format(IDirect3D9 *d, UINT a)
{
    D3DDISPLAYMODE m{};
    return SUCCEEDED(d->GetAdapterDisplayMode(a, &m)) ? m.Format : D3DFMT_X8R8G8B8;
}

D3DFORMAT deviceFormat(IDirect3DDevice9 *d)
{
    IDirect3D9 *api = nullptr;
    D3DDEVICE_CREATION_PARAMETERS p{};
    D3DFORMAT f = D3DFMT_X8R8G8B8;
    if (SUCCEEDED(d->GetCreationParameters(&p)) && SUCCEEDED(d->GetDirect3D(&api)) && api)
    {
        f = format(api, p.AdapterOrdinal);
        api->Release();
    }
    return f;
}

thread_local int depth = 0;
thread_local LARGE_INTEGER last{};
thread_local int lastCap = 0;
HWND gameWindow = nullptr;

bool focused()
{
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId() && (!gameWindow || !IsIconic(gameWindow));
}

void setGameWindow(HWND window)
{
    if (window)
        gameWindow = window;
}

void pace(bool foreground)
{
    int cap = cfg.fps;
    if (!foreground && cfg.backgroundFPS)
        cap = cap ? std::min(cap, cfg.backgroundFPS) : cfg.backgroundFPS;
    if (cap != lastCap)
    {
        last = {};
        lastCap = cap;
    }
    if (!cap)
        return;
    LARGE_INTEGER freq{}, now{};
    if (!QueryPerformanceFrequency(&freq) || !QueryPerformanceCounter(&now))
        return;
    LONGLONG period = freq.QuadPart / cap;
    if (last.QuadPart)
    {
        LONGLONG target = last.QuadPart + period;
        while (now.QuadPart < target)
        {
            double ms = 1000.0 * (target - now.QuadPart) / freq.QuadPart;
            if (ms > 2.0)
                Sleep(static_cast<DWORD>(ms - 1.0));
            else
                SwitchToThread();
            QueryPerformanceCounter(&now);
        }
    }
    last = now;
}

struct PresentGuard
{
    bool outer;

    PresentGuard() : outer(depth++ == 0)
    {
        if (outer)
        {
            const bool foreground = focused();
            QualityOfLife::Tick(gameWindow, foreground);
            pace(foreground);
        }
    }

    ~PresentGuard()
    {
        --depth;
    }

    void record(HRESULT hr)
    {
        if (!outer || hr != D3D_OK)
            return;
        static thread_local ULONGLONG start = 0;
        static thread_local unsigned frames = 0;
        static thread_local ULONGLONG titleStart = 0;
        static thread_local unsigned titleFrames = 0;
        static std::wstring originalTitle;
        static HWND titleWindow = nullptr;
        auto now = GetTickCount64();
        if (!start)
            start = now;
        ++frames;
        if (cfg.counter && gameWindow && IsWindow(gameWindow))
        {
            if (titleWindow != gameWindow)
            {
                wchar_t text[512]{};
                GetWindowTextW(gameWindow, text, 512);
                originalTitle = text[0] ? text : L"Disney Infinity";
                titleWindow = gameWindow;
                titleStart = now;
                titleFrames = 0;
            }
            ++titleFrames;
            if (now - titleStart >= 1000)
            {
                wchar_t suffix[64]{};
                _snwprintf_s(suffix, 64, _TRUNCATE, L" | %.1f FPS", 1000.0 * titleFrames / (now - titleStart));
                const std::wstring title = originalTitle + suffix;
                DWORD_PTR result = 0;
                SendMessageTimeoutW(gameWindow, WM_SETTEXT, 0, reinterpret_cast<LPARAM>(title.c_str()),
                                    SMTO_ABORTIFHUNG, 50, &result);
                titleStart = now;
                titleFrames = 0;
            }
        }
        if (now - start >= 5000)
        {
            char msg[128];
            std::snprintf(msg, sizeof(msg), "Presentation rate: %.1f FPS", 1000.0 * frames / (now - start));
            log(msg);
            start = now;
            frames = 0;
        }
    }
};

using Present = HRESULT(WINAPI *)(IDirect3DDevice9 *, const RECT *, const RECT *, HWND, const RGNDATA *);

HRESULT WINAPI onPresent(IDirect3DDevice9 *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *r)
{
    auto f = original<Present>(d, 17);
    if (!f)
        return D3DERR_INVALIDCALL;
    PresentGuard g;
    auto hr = f(d, a, b, w, r);
    g.record(hr);
    return hr;
}

using PresentEx = HRESULT(WINAPI *)(IDirect3DDevice9Ex *, const RECT *, const RECT *, HWND, const RGNDATA *,
                                    DWORD);

HRESULT WINAPI onPresentEx(IDirect3DDevice9Ex *d, const RECT *a, const RECT *b, HWND w, const RGNDATA *r,
                           DWORD flags)
{
    auto f = original<PresentEx>(d, 121);
    if (!f)
        return D3DERR_INVALIDCALL;
    PresentGuard g;
    auto hr = f(d, a, b, w, r, flags);
    g.record(hr);
    return hr;
}

using Reset = HRESULT(WINAPI *)(IDirect3DDevice9 *, D3DPRESENT_PARAMETERS *);

HRESULT WINAPI onReset(IDirect3DDevice9 *d, D3DPRESENT_PARAMETERS *pp)
{
    auto f = original<Reset>(d, 16);
    if (!f || !pp)
        return D3DERR_INVALIDCALL;
    auto p = *pp;
    D3DDEVICE_CREATION_PARAMETERS cp{};
    d->GetCreationParameters(&cp);
    HWND w = p.hDeviceWindow ? p.hDeviceWindow : cp.hFocusWindow;
    setGameWindow(w);
    auto mon = selectedMonitor(nearest(w));
    if (!overrideParams(p, mon, deviceFormat(d)))
        return f(d, pp);
    auto hr = f(d, &p);
    if (FAILED(hr))
    {
        log("Reset override failed; retrying original parameters");
        return f(d, pp);
    }
    *pp = p;
    adjustWindow(w, mon, p);
    logMode("Reset", p);
    last = {};
    return hr;
}

using ResetEx = HRESULT(WINAPI *)(IDirect3DDevice9Ex *, D3DPRESENT_PARAMETERS *, D3DDISPLAYMODEEX *);

HRESULT WINAPI onResetEx(IDirect3DDevice9Ex *d, D3DPRESENT_PARAMETERS *pp, D3DDISPLAYMODEEX *old)
{
    auto f = original<ResetEx>(d, 132);
    if (!f || !pp)
        return D3DERR_INVALIDCALL;
    auto p = *pp;
    D3DDEVICE_CREATION_PARAMETERS cp{};
    d->GetCreationParameters(&cp);
    HWND w = p.hDeviceWindow ? p.hDeviceWindow : cp.hFocusWindow;
    setGameWindow(w);
    auto mon = selectedMonitor(nearest(w));
    if (!overrideParams(p, mon, deviceFormat(d)))
        return f(d, pp, old);
    auto m = exMode(p, old);
    auto hr = f(d, &p, p.Windowed ? nullptr : &m);
    if (FAILED(hr))
    {
        log("ResetEx override failed; retrying original parameters");
        return f(d, pp, old);
    }
    *pp = p;
    adjustWindow(w, mon, p);
    logMode("ResetEx", p);
    last = {};
    return hr;
}

using Sampler9 = HRESULT(WINAPI *)(IDirect3DDevice9 *, DWORD, D3DSAMPLERSTATETYPE, DWORD);

HRESULT WINAPI onSampler9(IDirect3DDevice9 *device, DWORD sampler, D3DSAMPLERSTATETYPE type, DWORD value)
{
    auto f = original<Sampler9>(device, 69);
    if (!f)
        return D3DERR_INVALIDCALL;
    D3DCAPS9 caps{};
    if (cfg.anisotropy && SUCCEEDED(device->GetDeviceCaps(&caps)) && caps.MaxAnisotropy > 1)
    {
        const DWORD level = std::min<DWORD>(caps.MaxAnisotropy, static_cast<DWORD>(cfg.anisotropy));
        if (type == D3DSAMP_MAXANISOTROPY)
            value = level;
        else if (type == D3DSAMP_MINFILTER && value == D3DTEXF_LINEAR &&
                 (caps.TextureFilterCaps & D3DPTFILTERCAPS_MINFANISOTROPIC))
        {
            if (SUCCEEDED(f(device, sampler, D3DSAMP_MAXANISOTROPY, level)))
                value = D3DTEXF_ANISOTROPIC;
        }
    }
    return f(device, sampler, type, value);
}

void hookDevice(IDirect3DDevice9 *d)
{
    if (!d)
        return;
    HOOK(d, 16, onReset);
    HOOK(d, 17, onPresent);
    if (cfg.anisotropy)
        HOOK(d, 69, onSampler9);
}

void hookDeviceEx(IDirect3DDevice9Ex *d)
{
    if (!d)
        return;
    hookDevice(d);
    HOOK(d, 121, onPresentEx);
    HOOK(d, 132, onResetEx);
}

using Create = HRESULT(WINAPI *)(IDirect3D9 *, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS *,
                                 IDirect3DDevice9 **);

HRESULT WINAPI onCreate(IDirect3D9 *d, UINT a, D3DDEVTYPE t, HWND w, DWORD flags, D3DPRESENT_PARAMETERS *pp,
                        IDirect3DDevice9 **out)
{
    auto f = original<Create>(d, 16);
    if (!f || !pp || !out)
        return D3DERR_INVALIDCALL;
    auto p = *pp;
    HWND wnd = p.hDeviceWindow ? p.hDeviceWindow : w;
    auto mon = d->GetAdapterMonitor(a);
    if (!mon)
        mon = nearest(wnd);
    mon = selectedMonitor(mon);
    bool changed = overrideParams(p, mon, format(d, a));
    auto hr = changed ? f(d, a, t, w, flags, &p, out) : f(d, a, t, w, flags, pp, out);
    if (changed && FAILED(hr))
    {
        log("CreateDevice override failed; retrying original parameters");
        changed = false;
        hr = f(d, a, t, w, flags, pp, out);
    }
    if (SUCCEEDED(hr) && *out)
    {
        if (changed)
        {
            *pp = p;
            adjustWindow(wnd, mon, p);
        }
        setGameWindow(wnd);
        logMode("CreateDevice", *pp);
        hookDevice(*out);
    }
    return hr;
}

using CreateEx = HRESULT(WINAPI *)(IDirect3D9Ex *, UINT, D3DDEVTYPE, HWND, DWORD, D3DPRESENT_PARAMETERS *,
                                   D3DDISPLAYMODEEX *, IDirect3DDevice9Ex **);

HRESULT WINAPI onCreateEx(IDirect3D9Ex *d, UINT a, D3DDEVTYPE t, HWND w, DWORD flags,
                          D3DPRESENT_PARAMETERS *pp, D3DDISPLAYMODEEX *old, IDirect3DDevice9Ex **out)
{
    auto f = original<CreateEx>(d, 20);
    if (!f || !pp || !out)
        return D3DERR_INVALIDCALL;
    auto p = *pp;
    HWND wnd = p.hDeviceWindow ? p.hDeviceWindow : w;
    auto mon = d->GetAdapterMonitor(a);
    if (!mon)
        mon = nearest(wnd);
    mon = selectedMonitor(mon);
    bool changed = overrideParams(p, mon, format(d, a));
    auto m = exMode(p, old);
    auto hr = changed ? f(d, a, t, w, flags, &p, p.Windowed ? nullptr : &m, out)
                      : f(d, a, t, w, flags, pp, old, out);
    if (changed && FAILED(hr))
    {
        log("CreateDeviceEx override failed; retrying original parameters");
        changed = false;
        hr = f(d, a, t, w, flags, pp, old, out);
    }
    if (SUCCEEDED(hr) && *out)
    {
        if (changed)
        {
            *pp = p;
            adjustWindow(wnd, mon, p);
        }
        setGameWindow(wnd);
        logMode("CreateDeviceEx", *pp);
        hookDeviceEx(*out);
    }
    return hr;
}

using Factory9 = IDirect3D9 *(WINAPI *)(UINT);
using FactoryEx = HRESULT(WINAPI *)(UINT, IDirect3D9Ex **);
Factory9 real9 = nullptr;
FactoryEx realEx = nullptr;

IDirect3D9 *WINAPI onFactory9(UINT sdk)
{
    auto d = real9 ? real9(sdk) : nullptr;
    if (d)
    {
        HOOK(d, 16, onCreate);
        log("Direct3DCreate9 intercepted");
    }
    return d;
}

HRESULT WINAPI onFactoryEx(UINT sdk, IDirect3D9Ex **out)
{
    auto hr = realEx ? realEx(sdk, out) : D3DERR_NOTAVAILABLE;
    if (SUCCEEDED(hr) && out && *out)
    {
        HOOK(*out, 16, onCreate);
        HOOK(*out, 20, onCreateEx);
        log("Direct3DCreate9Ex intercepted");
    }
    return hr;
}

using GPA = FARPROC(WINAPI *)(HMODULE, LPCSTR);
GPA realGPA = nullptr;
HMODULE d3d = nullptr;

FARPROC WINAPI onGPA(HMODULE m, LPCSTR name)
{
    auto f = realGPA(m, name);
    if (m == d3d && reinterpret_cast<ULONG_PTR>(name) > 65535 && f)
    {
        if (!std::strcmp(name, "Direct3DCreate9Ex") && realEx)
            return reinterpret_cast<FARPROC>(onFactoryEx);
        if (!std::strcmp(name, "Direct3DCreate9") && real9)
            return reinterpret_cast<FARPROC>(onFactory9);
    }
    return f;
}

using Create11 = decltype(&D3D11CreateDeviceAndSwapChain);
Create11 real11 = nullptr;
using Present11 = HRESULT(WINAPI *)(IDXGISwapChain *, UINT, UINT);

HRESULT WINAPI onPresent11(IDXGISwapChain *sc, UINT interval, UINT flags)
{
    auto f = original<Present11>(sc, 8);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    if (flags & DXGI_PRESENT_TEST)
        return f(sc, interval, flags);
    PresentGuard g;
    if (cfg.vsync != -1)
    {
        interval = cfg.vsync ? 1u : 0u;
        if (interval)
            flags &= ~0x200u;
    }
    auto hr = f(sc, interval, flags);
    g.record(hr);
    return hr;
}

using Sampler11 = HRESULT(WINAPI *)(ID3D11Device *, const D3D11_SAMPLER_DESC *, ID3D11SamplerState **);

HRESULT WINAPI onSampler11(ID3D11Device *device, const D3D11_SAMPLER_DESC *desc, ID3D11SamplerState **out)
{
    auto f = original<Sampler11>(device, 23);
    if (!f)
        return E_FAIL;
    if (!desc || !cfg.anisotropy || desc->Filter != D3D11_FILTER_MIN_MAG_MIP_LINEAR)
        return f(device, desc, out);
    auto changed = *desc;
    changed.Filter = D3D11_FILTER_ANISOTROPIC;
    changed.MaxAnisotropy = static_cast<UINT>(cfg.anisotropy);
    auto hr = f(device, &changed, out);
    return FAILED(hr) ? f(device, desc, out) : hr;
}

using Fullscreen11 = HRESULT(WINAPI *)(IDXGISwapChain *, BOOL, IDXGIOutput *);

HRESULT WINAPI onFullscreen11(IDXGISwapChain *sc, BOOL fullscreen, IDXGIOutput *output)
{
    auto f = original<Fullscreen11>(sc, 10);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    if (cfg.window == Window::Windowed || cfg.window == Window::Borderless)
    {
        fullscreen = FALSE;
        output = nullptr;
    }
    return f(sc, fullscreen, output);
}

HRESULT WINAPI onCreate11(IDXGIAdapter *adapter, D3D_DRIVER_TYPE type, HMODULE software, UINT flags,
                          const D3D_FEATURE_LEVEL *levels, UINT count, UINT sdk,
                          const DXGI_SWAP_CHAIN_DESC *desc, IDXGISwapChain **sc, ID3D11Device **device,
                          D3D_FEATURE_LEVEL *feature, ID3D11DeviceContext **context)
{
    if (!real11)
        return E_FAIL;
    if (!desc)
        return real11(adapter, type, software, flags, levels, count, sdk, desc, sc, device, feature, context);
    auto d = *desc;
    bool changed = false;
    if (cfg.width && cfg.height)
    {
        d.BufferDesc.Width = cfg.width;
        d.BufferDesc.Height = cfg.height;
        changed = true;
    }
    if (cfg.window == Window::Windowed || cfg.window == Window::Borderless)
    {
        d.Windowed = TRUE;
        d.BufferDesc.RefreshRate = {0, 0};
        changed = true;
    }
    if (cfg.window == Window::Exclusive)
    {
        d.Windowed = FALSE;
        d.BufferDesc.RefreshRate = {0, 0};
        changed = true;
    }
    auto mon = selectedMonitor(nearest(d.OutputWindow));
    if (cfg.window == Window::Borderless)
    {
        auto r = monitorRect(mon);
        d.BufferDesc.Width = r.right - r.left;
        d.BufferDesc.Height = r.bottom - r.top;
    }
    if (!d.Windowed && validRefresh(mon, d.BufferDesc.Width, d.BufferDesc.Height, cfg.refresh))
    {
        d.BufferDesc.RefreshRate = {static_cast<UINT>(cfg.refresh), 1};
        changed = true;
    }
    auto hr = real11(adapter, type, software, flags, levels, count, sdk, changed ? &d : desc, sc, device,
                     feature, context);
    if (changed && FAILED(hr))
    {
        log("D3D11 override failed; retrying original swap-chain parameters");
        changed = false;
        hr = real11(adapter, type, software, flags, levels, count, sdk, desc, sc, device, feature, context);
    }
    if (SUCCEEDED(hr) && sc && *sc)
    {
        DXGI_SWAP_CHAIN_DESC actual{};
        if (SUCCEEDED((*sc)->GetDesc(&actual)))
        {
            D3DPRESENT_PARAMETERS p{};
            p.Windowed = actual.Windowed;
            p.BackBufferWidth = actual.BufferDesc.Width;
            p.BackBufferHeight = actual.BufferDesc.Height;
            if (changed)
                adjustWindow(actual.OutputWindow, mon, p);
            setGameWindow(actual.OutputWindow);
            logMode("D3D11 swap chain", p);
        }
        HOOK(*sc, 8, onPresent11);
        if (cfg.anisotropy && device && *device)
            HOOK(*device, 23, onSampler11);
        if (changed)
            HOOK(*sc, 10, onFullscreen11);
        log("DXGI Present intercepted");
    }
    return hr;
}

void installGraphics3()
{
    auto module = GetModuleHandleW(L"d3d11.dll");
    if (!module)
        module = LoadLibraryW(L"d3d11.dll");
    if (!module)
    {
        log("D3D11 unavailable");
        return;
    }
    real11 = reinterpret_cast<Create11>(GetProcAddress(module, "D3D11CreateDeviceAndSwapChain"));
    if (!real11 || !write32(0x1d3ae08, reinterpret_cast<U32>(onCreate11)))
    {
        log("D3D11 delay-IAT hook failed");
        return;
    }
    log("D3D11 factory interception installed");
}

void installGraphics(int edition)
{
    const U32 gpa = edition == 2 ? 0x116f2b4 : 0xe542a8, factory = edition == 2 ? 0x158e808 : 0x1207868;

    d3d = GetModuleHandleW(L"d3d9.dll");
    if (!d3d)
        d3d = LoadLibraryW(L"d3d9.dll");
    if (!d3d)
    {
        log("D3D9 unavailable");
        return;
    }
    real9 = reinterpret_cast<Factory9>(GetProcAddress(d3d, "Direct3DCreate9"));
    realEx = reinterpret_cast<FactoryEx>(GetProcAddress(d3d, "Direct3DCreate9Ex"));

    realGPA = reinterpret_cast<GPA>(read32(gpa));
    if (realGPA && !write32(gpa, reinterpret_cast<U32>(onGPA)))
        log("GetProcAddress IAT patch failed");
    if (real9 && !write32(factory, reinterpret_cast<U32>(onFactory9)))
        log("Direct3DCreate9 delay-IAT patch failed");
    log("Graphics interception installed (factory path will be logged when used)");
}
}

extern "C" __declspec(dllexport) void __cdecl InfinityFixInitialize()
{
    try
    {
        base = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
        readConfig();
        log("--- InfinityFix " INFINITYFIX_VERSION " startup ---");

        const auto *dos = reinterpret_cast<const IMAGE_DOS_HEADER *>(base);
        if (!base || dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew < 0 || dos->e_lfanew > 0x1000)
        {
            log("Invalid runtime PE");
            return;
        }
        const auto *pe = reinterpret_cast<const IMAGE_NT_HEADERS32 *>(base + dos->e_lfanew);
        if (pe->Signature != IMAGE_NT_SIGNATURE || pe->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
            pe->FileHeader.NumberOfSections != 8)
        {
            log("Unsupported runtime PE");
            return;
        }
        const bool game3 =
            pe->FileHeader.TimeDateStamp == 0x5851c5d1 && pe->OptionalHeader.SizeOfImage == 0x209d000;
        const bool game2 =
            pe->FileHeader.TimeDateStamp == 0x58544921 && pe->OptionalHeader.SizeOfImage == 0x184f000;
        const bool game1 =
            pe->FileHeader.TimeDateStamp == 0x58535b84 && pe->OptionalHeader.SizeOfImage == 0x1513000;
        if (game3)
        {
            const BYTE entry[] = {0xe8, 0xda, 0xf2, 0, 0, 0xe9, 0x89, 0xfe, 0xff, 0xff};
            if (std::memcmp(base + 0xeb9b2a, entry, sizeof(entry)) ||
                read32(0x459b2) != reinterpret_cast<U32>(base) + 0x1bad708)
            {
                log("3.0 runtime guard mismatch");
                return;
            }
        }
        else if (game2)
        {
            const BYTE entry[] = {0xe8, 0x37, 0x75, 0, 0, 0xe9, 0x89, 0xfe, 0xff, 0xff};
            if (std::memcmp(base + 0x26103, entry, sizeof(entry)) ||
                read32(0xa56c2) != reinterpret_cast<U32>(base) + 0x148170c)
            {
                log("2.0 runtime guard mismatch");
                return;
            }
        }
        else if (!game1 || read32(0x256f0) != 0x00689ae8 || base[0x256f4] != 0 ||
                 read32(0x98ec2) != reinterpret_cast<U32>(base) + countRva)
        {
            log("Unsupported runtime image; not applying any changes");
            return;
        }
        const int edition = game3 ? 3 : game2 ? 2 : 1;
        int argc = 0;
        LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
        bool safe = false;
        if (argv)
        {
            for (int i = 1; i < argc; ++i)
                if (!_wcsicmp(argv[i], L"-infinityfix-safe"))
                    safe = true;
            LocalFree(argv);
        }
        if (safe)
        {
            cfg = Settings{};
            cfg.expand = false;
            log("Safe startup: graphics overrides disabled for this launch");
        }
        log(game3   ? "Game profile: Disney Infinity 3.0"
            : game2 ? "Game profile: Disney Infinity 2.0"
                    : "Game profile: Disney Infinity 1.0");
        if (cfg.dpi)
        {
            auto user = GetModuleHandleW(L"user32.dll");
            using DPI = BOOL(WINAPI *)();
            auto f = reinterpret_cast<DPI>(GetProcAddress(user, "SetProcessDPIAware"));
            if (f)
                f();
        }
        QualityOfLife::Initialize(ini, edition, log);
        skipStartupLogos(edition);
        extendModes(edition);
        if (game3)
            installGraphics3();
        else
            installGraphics(edition);
        NativeMenu::Initialize(base, ini, log, edition);
        ControllerFix::Initialize(base, ini, log, edition);
        log("InfinityFix initialized");
    }
    catch (...)
    {
        if (!logfile.empty())
            log("Initialization exception; review log before continuing");
    }
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID)
{
    return TRUE;
}
