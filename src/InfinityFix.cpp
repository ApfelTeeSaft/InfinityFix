#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "Controllers.h"
#include "NativeMenu.h"
#include "QualityOfLife.h"
#include "RuntimePolicy.h"
#include "DisplayRecovery.h"
#include "FpsOverlay.h"
#include <shellapi.h>
#include <d3d9.h>
#include <d3d11.h>
#include <dxgi.h>
#include <algorithm>
#include <array>
#include <atomic>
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
    bool expand = true;
    int dpi = 0;
    int fps = 0, vsync = -1, backgroundFPS = 0;
    int monitor = 0, refresh = 0, anisotropy = 0, fovOffset = 0;
    bool counter = false, skipLogos = false, aspectFov = false, hudCenter = false, movieFraming = false;
    int hudScale = 100, hudInset = 0;
    U32 width = 0, height = 0;
    Window window = Window::Native;
} cfg;

struct LiveSettings
{
    std::atomic<int> fps{0}, backgroundFPS{0}, vsync{-1}, fovOffset{0};
    std::atomic<bool> counter{false}, aspectFov{false}, movieFraming{false}, hudCenter{false};
    std::atomic<int> hudScale{100}, hudInset{0};
    std::atomic<ULONGLONG> lastRead{0};
    bool enabled = false;
} live;

std::wstring ini, logfile;
std::mutex logLock, hookLock;
constexpr size_t logLimit = 1024 * 1024;
size_t logBytes = 0;
bool logReady = false;

void resetLog()
{
    std::lock_guard<std::mutex> l(logLock);
    FILE *f = nullptr;
    logReady = !_wfopen_s(&f, logfile.c_str(), L"wb") && f;
    logBytes = 0;
    if (f)
        std::fclose(f);
}

std::array<Mode, 1024> modes{};
std::vector<std::pair<void **, void *>> hooks;
BYTE *base = nullptr;

void log(const char *msg)
{
    std::lock_guard<std::mutex> l(logLock);
    const size_t length = std::strlen(msg);
    if (!logReady || length >= logLimit || logBytes > logLimit - length - 1)
        return;
    FILE *f = nullptr;
    if (!_wfopen_s(&f, logfile.c_str(), L"ab") && f)
    {
        logBytes += std::fwrite(msg, 1, length, f);
        logBytes += std::fwrite("\n", 1, 1, f);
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

int validFPS(int value)
{
    return value == 30 || value == 60 || value == 120 || value == 144 || value == 165 || value == 240 ? value : 0;
}

int validBackgroundFPS(int value)
{
    return value == 15 || value == 30 || value == 60 ? value : 0;
}

int validVSync(int value)
{
    return value == 0 || value == 1 ? value : -1;
}

void initializeLive(bool safe)
{
    live.fps = cfg.fps;
    live.backgroundFPS = cfg.backgroundFPS;
    live.vsync = cfg.vsync;
    live.counter = cfg.counter;
    live.fovOffset = cfg.fovOffset;
    live.aspectFov = cfg.aspectFov;
    live.movieFraming = cfg.movieFraming;
    live.hudCenter = cfg.hudCenter;
    live.hudScale = cfg.hudScale;
    live.hudInset = cfg.hudInset;
    live.enabled = !safe;
}

void refreshLive()
{
    if (!live.enabled)
        return;
    const auto now = GetTickCount64();
    auto previous = live.lastRead.load(std::memory_order_relaxed);
    if (now - previous < 250 || !live.lastRead.compare_exchange_strong(previous, now))
        return;
    live.fps = validFPS(readInt(L"FPSLimit", 0));
    live.backgroundFPS = validBackgroundFPS(readInt(L"BackgroundFPS", 0));
    live.vsync = validVSync(readInt(L"VSync", -1));
    live.counter = readInt(L"FPSCounter", 0) != 0;
    live.fovOffset = RuntimePolicy::ValidFovOffset(readInt(L"FOVOffset", 0));
    live.aspectFov = readInt(L"AspectFOV", 0) == 1;
    live.movieFraming = readInt(L"MovieFraming", 0) == 1;
    live.hudCenter = readInt(L"HUDCenter", 0) == 1;
    live.hudScale = RuntimePolicy::ValidHudScale(readInt(L"HUDScale", 100));
    live.hudInset = RuntimePolicy::ValidHudInset(readInt(L"HUDSafeZone", 0));
}

void readConfig(bool &safe)
{
    wchar_t path[32768]{};
    GetModuleFileNameW(nullptr, path, static_cast<DWORD>(std::size(path)));
    auto dir = std::filesystem::path(path).parent_path();
    ini = (dir / L"InfinityFix.ini").wstring();
    logfile = (dir / L"InfinityFix.log").wstring();
    DisplayRecovery::Begin(ini, safe);
    cfg.expand = readInt(L"ExpandResolutions", 1) != 0;
    cfg.dpi = std::clamp(readInt(L"DPIAware", 0), 0, 2);
    cfg.fps = validFPS(readInt(L"FPSLimit", 0));
    cfg.backgroundFPS = validBackgroundFPS(readInt(L"BackgroundFPS", 0));
    cfg.counter = readInt(L"FPSCounter", 0) != 0;
    cfg.skipLogos = readInt(L"SkipStartupLogos", 0) != 0;
    cfg.monitor = std::clamp(readInt(L"Monitor", 0), 0, 32);
    cfg.refresh = std::clamp(readInt(L"RefreshRate", 0), 0, 480);
    cfg.anisotropy = readInt(L"Anisotropy", 0);
    if (cfg.anisotropy != 2 && cfg.anisotropy != 4 && cfg.anisotropy != 8 && cfg.anisotropy != 16)
        cfg.anisotropy = 0;
    cfg.vsync = validVSync(readInt(L"VSync", -1));
    cfg.fovOffset = RuntimePolicy::ValidFovOffset(readInt(L"FOVOffset", 0));
    cfg.aspectFov = readInt(L"AspectFOV", 0) == 1;
    cfg.hudCenter = readInt(L"HUDCenter", 0) == 1;
    cfg.movieFraming = readInt(L"MovieFraming", 0) == 1;
    cfg.hudScale = RuntimePolicy::ValidHudScale(readInt(L"HUDScale", 100));
    cfg.hudInset = RuntimePolicy::ValidHudInset(readInt(L"HUDSafeZone", 0));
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

struct LogoPlayback
{
    U32 enqueueCall;
    U32 enqueue;
    U32 playCall;
    U32 play;
    U32 pollOperand;
    U32 poll;
    U32 frameCheck;
    U32 handleOffset;
};

constexpr LogoPlayback sequelLogos[] = {
    {0xc8de49, 0x2c0e00, 0xc8de57, 0x2c1bb0, 0x2c1c71, 0x2c0f20, 0x2c1a49, 0x384},
    {0xf8d776, 0x27d760, 0xf8d784, 0x27f000, 0x27f0d1, 0x27d8b0, 0x27ec6d, 0x44}
};

using EnqueueLogo = bool(__thiscall *)(void *, const char *, int, float, int);
using PlayLogo = bool(__thiscall *)(void *, BYTE *);
using PollLogo = int(__thiscall *)(void *);
EnqueueLogo originalEnqueueLogo{};
PlayLogo originalPlayLogo{};
PollLogo originalPollLogo{};
std::atomic<U32> presentedFrames{0};

U32 movieHandleOffset{};

struct LogoState
{
    void *owner = nullptr;
    bool queued = false;
    bool active = false;
    bool requested = false;
    ULONGLONG startTime = 0;
    ULONGLONG minimumTime = 0;
};

thread_local LogoState logoState;

bool isStartupLogo(const char *name)
{
    if (!name)
        return false;
    constexpr const char *names[] = {"%1/AvLogo", "%1/StudioLogos", "%1/DIS", "%1/Lucasfilm", "%1/Marvel_Intro"};
    for (auto value : names)
        if (!std::strcmp(name, value))
            return true;
    return false;
}

BYTE *currentMovie(void *owner)
{
    if (!owner || !movieHandleOffset)
        return nullptr;
    BYTE *player{};
    std::memcpy(&player, owner, sizeof(player));
    if (!player)
        return nullptr;
    BYTE *handle{};
    std::memcpy(&handle, player + movieHandleOffset, sizeof(handle));
    return handle;
}

bool __fastcall enqueueStartupLogo(void *self, void *, const char *name, int skippable, float minimum, int flags)
{
    logoState = {};
    const bool eligible = skippable && isStartupLogo(name) && minimum >= -1.0f && minimum < 60.0f;
    const bool result = originalEnqueueLogo(self, name, skippable, minimum, flags);
    logoState.owner = self;
    logoState.queued = eligible && result;
    if (logoState.queued)
    {
        logoState.minimumTime = static_cast<ULONGLONG>(std::max(minimum, 0.0f) * 1000.0f);
        char msg[160];
        std::snprintf(msg, sizeof(msg), "Startup logo queued: %s (minimum %llu ms)", name, logoState.minimumTime);
        log(msg);
    }
    return result;
}

bool __fastcall playStartupLogo(void *self, void *, BYTE *interrupted)
{
    const bool eligible = logoState.queued && logoState.owner == self && !currentMovie(self);
    logoState.queued = false;
    logoState.active = eligible;
    logoState.requested = false;
    logoState.startTime = GetTickCount64();
    const bool moreMovies = originalPlayLogo(self, interrupted);
    if (eligible)
        log(logoState.requested ? "Startup logo: native playback cleanup returned" :
                                  "Startup logo: normal playback retained");
    logoState = {};
    return moreMovies;
}

int __fastcall pollStartupLogo(void *self, void *)
{
    const int result = originalPollLogo(self);
    if (result || !logoState.active || logoState.owner != self || logoState.requested)
        return result;
    const auto handle = currentMovie(self);
    if (!handle)
        return result;
    U32 total{}, frame{};
    std::memcpy(&total, handle + 8, sizeof(total));
    std::memcpy(&frame, handle + 12, sizeof(frame));
    if (!RuntimePolicy::CanSkipLogo(false, true, false, GetTickCount64() - logoState.startTime,
                                    logoState.minimumTime, frame, total))
        return result;
    logoState.requested = true;
    char msg[128];
    std::snprintf(msg, sizeof(msg), "Startup logo: requesting native skip at Bink frame %u/%u", frame, total);
    log(msg);
    return 1;
}

bool matchesCall(U32 site, U32 target)
{
    return base[site] == 0xe8 && read32(site + 1) == target - site - 5;
}

struct CameraProjection
{
    U32 update, resolver, ride, target, track;
};

constexpr CameraProjection cameraProjections[] = {
    {0xd82a90, 0xd7e0d0, 0xf4add4, 0, 0},
    {0x106a010, 0x1065820, 0x128a714, 0, 0},
    {0x14b4cf0, 0x14aea20, 0x1934a9c, 0x1a03dac, 0x191653c}
};

const CameraProjection *cameraProfile{};
std::atomic<bool> projectionLogged{false}, protectedCameraLogged{false};
std::atomic<U32> renderSize{0};
std::atomic<bool> renderWindowed{false};
std::atomic<U32> desktopSizeOverride{0};
std::atomic<int> desktopModeOverride{-1};

Window effectiveWindow()
{
    const int mode = desktopModeOverride.load();
    return mode < 0 ? cfg.window : static_cast<Window>(mode);
}

void recordRenderSize(U32 width, U32 height)
{
    if (width >= 640 && height >= 480 && width <= 16384 && height <= 16384)
        renderSize = (width << 16) | height;
    else
        renderSize = 0;
}

void recordRenderSize9(IDirect3DDevice9 *device)
{
    IDirect3DSwapChain9 *chain{};
    D3DPRESENT_PARAMETERS params{};
    renderWindowed = false;
    if (SUCCEEDED(device->GetSwapChain(0, &chain)) && chain)
    {
        if (SUCCEEDED(chain->GetPresentParameters(&params)))
            renderWindowed = params.Windowed != FALSE;
        chain->Release();
    }
    IDirect3DSurface9 *surface{};
    D3DSURFACE_DESC desc{};
    if (SUCCEEDED(device->GetBackBuffer(0, 0, D3DBACKBUFFER_TYPE_MONO, &surface)) && surface)
    {
        if (SUCCEEDED(surface->GetDesc(&desc)))
            recordRenderSize(desc.Width, desc.Height);
        else
            renderSize = 0;
        surface->Release();
    }
    else
        renderSize = 0;
}

void recordRenderSize11(IDXGISwapChain *chain)
{
    DXGI_SWAP_CHAIN_DESC desc{};
    BOOL fullscreen = TRUE;
    renderWindowed = SUCCEEDED(chain->GetFullscreenState(&fullscreen, nullptr)) && !fullscreen;
    if (SUCCEEDED(chain->GetDesc(&desc)))
        recordRenderSize(desc.BufferDesc.Width, desc.BufferDesc.Height);
    else
        renderSize = 0;
}

struct MovieQuadProfile
{
    U32 submitSite, submit, initialize;
};

constexpr MovieQuadProfile movieQuadProfiles[] = {
    {0xd9b093, 0xbaed0, 0x5fde80},
    {0x2c07e3, 0xc48e0, 0x2bfdb0},
    {0x27d430, 0x80140, 0x27c620}
};

using SubmitMovieQuad = void(__cdecl *)(void *, void *, float *);
SubmitMovieQuad nativeMovieQuad{};

void __cdecl submitMovieQuad(void *command, void *material, float *vertices)
{
    if (live.movieFraming.load())
    {
        const U32 size = renderSize.load();
        if (RuntimePolicy::FitMovieQuad(vertices, size >> 16, size & 0xffff))
        {
            static std::atomic<bool> reported{false};
            if (!reported.exchange(true))
                log("Native movie quad: centered 16:9 framing applied");
        }
    }
    nativeMovieQuad(command, material, vertices);
}

bool installMovieFraming(int edition)
{
    const auto &p = movieQuadProfiles[edition - 1];
    constexpr BYTE quadEntry[] = {0xf3, 0x0f, 0x10, 0x05};
    constexpr BYTE branch[] = {0x51, 0xeb, 0x06};
    constexpr BYTE submitEntry[] = {0x8b, 0x44, 0x24, 0x0c, 0x8b, 0x4c, 0x24, 0x08};
    constexpr BYTE cleanup[] = {0x83, 0xc4, 0x0c, 0x6a, 0x00, 0x56, 0x57};
    if (!matchesCall(p.submitSite, p.submit) || !matchesCall(p.submitSite - 12, p.initialize) ||
        std::memcmp(base + p.submitSite - 15, branch, sizeof(branch)) ||
        base[p.submitSite - 7] != 0x50 || base[p.submitSite - 6] != 0x68 || base[p.submitSite - 1] != 0x57 ||
        std::memcmp(base + p.initialize, quadEntry, sizeof(quadEntry)) ||
        std::memcmp(base + p.submit, submitEntry, sizeof(submitEntry)) ||
        std::memcmp(base + p.submitSite + 11, cleanup, sizeof(cleanup)))
    {
        log("Movie quad guard mismatch; keeping native movie framing");
        return false;
    }
    nativeMovieQuad = reinterpret_cast<SubmitMovieQuad>(base + p.submit);
    if (!write32(p.submitSite + 1, reinterpret_cast<U32>(submitMovieQuad) - reinterpret_cast<U32>(base + p.submitSite + 5)))
        return false;
    log("Native movie framing hook installed");
    return true;
}

using ProjectionGetter = float(__thiscall *)(void *);

float __fastcall cameraReadNative(void *controller, void *camera)
{
    const auto getter = reinterpret_cast<ProjectionGetter>((*static_cast<void ***>(controller))[2]);
    const float original = getter(controller);
    const int offset = live.fovOffset.load();
    const bool aspect = live.aspectFov.load();
    if ((!offset && !aspect) || !cameraProfile || !camera)
        return original;
    const U32 table = *static_cast<const U32 *>(camera) - reinterpret_cast<U32>(base);
    if (table == cameraProfile->ride || (cameraProfile->target && table == cameraProfile->target) ||
        (cameraProfile->track && table == cameraProfile->track))
    {
        if (!protectedCameraLogged.exchange(true))
            log("Native ride/scripted camera: original FOV retained");
        return original;
    }
    float adjusted = RuntimePolicy::AdjustedFov(original, offset);
    if (aspect)
    {
        const U32 size = renderSize.load();
        adjusted = RuntimePolicy::HorizontalFov(adjusted, size >> 16, size & 0xffff);
    }
    if (adjusted != original && original >= 20.0f && original <= 140.0f && !projectionLogged.exchange(true))
    {
        char msg[128];
        std::snprintf(msg, sizeof(msg), "Native active camera FOV: %.2f -> %.2f degrees (camera RVA %08x)",
                      original, adjusted, table);
        log(msg);
    }
    return adjusted;
}

__declspec(naked) void cameraRead1()
{
    __asm
    {
        mov edx, edi
        jmp cameraReadNative
    }
}

__declspec(naked) void cameraRead23()
{
    __asm
    {
        mov edx, esi
        jmp cameraReadNative
    }
}

bool installCameraProjection(int edition)
{
    const auto &p = cameraProjections[edition - 1];
    const BYTE entry[] = {0x51, 0x56, 0x57, 0x8b, static_cast<BYTE>(edition == 1 ? 0xf9 : 0xf1)};
    constexpr BYTE getter[] = {0x8b, 0x10, 0x8b, 0xc8, 0x8b, 0x42, 0x08, 0xff, 0xd0, 0xd9, 0x5c, 0x24, 0x08};
    if (std::memcmp(base + p.update, entry, sizeof(entry)) || !matchesCall(p.update + 5, p.resolver) ||
        std::memcmp(base + p.update + 10, getter, sizeof(getter)))
    {
        log("Camera getter guard mismatch; keeping native FOV");
        return false;
    }
    cameraProfile = &p;
    const U32 site = p.update + 14;
    const auto hook = edition == 1 ? cameraRead1 : cameraRead23;
    BYTE call[5] = {0xe8};
    const U32 relative = reinterpret_cast<U32>(hook) - reinterpret_cast<U32>(base + site + 5);
    std::memcpy(call + 1, &relative, sizeof(relative));
    if (!writeMemory(base + site, call, sizeof(call)))
    {
        log("Camera getter hook failed; keeping native FOV");
        return false;
    }
    log("Native active camera FOV hook installed");
    return true;
}

struct HudViewportProfile
{
    U32 movieTable, setter, definitionTable, urlGetter, definitionGetter, viewportGetter, advance;
    BYTE urlOffset;
};

constexpr HudViewportProfile hudProfiles[] = {
    {0xec747c, 0x47e850, 0xec51c4, 0x462060, 0x459ed0, 0x4529e0, 0x4a3990, 0x1c},
    {0x11ef6a4, 0x4ded40, 0x11ee024, 0x4deb70, 0x4eeb00, 0x4b0d90, 0x504490, 0x38},
    {0x1758284, 0x4b4720, 0x1756c04, 0x4b43e0, 0x48e670, 0x486a20, 0x4d9a70, 0x40}
};

using SetViewport = void(__thiscall *)(void *, const RuntimePolicy::MovieViewport *);
using GetMovieDefinition = void *(__thiscall *)(void *);
using GetMovieURL = const char *(__thiscall *)(void *);
using GetViewport = void(__thiscall *)(void *, RuntimePolicy::MovieViewport *);
using AdvanceMovie = float(__thiscall *)(void *, float, unsigned, bool);
SetViewport nativeSetViewport{};
GetViewport nativeGetViewport{};
AdvanceMovie nativeAdvanceMovie{};
GetMovieDefinition nativeMovieDefinition{};
GetMovieURL nativeMovieURL{};
U32 hudMovieTable{}, hudDefinitionTable{};
std::atomic<bool> hudLogged{false}, hudCandidateLogged{false};

void *hudMovieDefinition(void *movie)
{
    constexpr const char *names[] = {
        "hud_playerinfo", "hud_collection", "hud_counter", "hud_lapcounter", "hud_mempermeter", "hud_place", "hud_scoreboard", "hud_timer",
        "hud_countdown", "hud_playermeters", "hud_bossmeters", "hud_leaderboard", "hud_playerposition",
        "hud_shiphealthmeter", "hud_cannonmeter", "hud_race_timer", "hud_race_weapons", "hud_race_splittime",
        "hud_lapprogress", "hud_arcademultiplier", "hud_combo", "hud_stealthmeter", "hud_ammocounter",
        "hud_combocache", "hud_combomultiplier", "hud_combototal", "player_hud_combined",
        "player_hud_combined_mba", "player_hud_all_inone_mba", "mba_hud_gamemodes", "mba_hud_timer", "mba_hud_timer_countdown"
    };
    __try
    {
        if (!movie || *static_cast<const U32 *>(movie) != hudMovieTable)
            return nullptr;
        auto *definition = nativeMovieDefinition(movie);
        if (!definition || *static_cast<const U32 *>(definition) != hudDefinitionTable)
            return nullptr;
        const char *url = nativeMovieURL(definition);
        if (!url)
            return nullptr;
        const char *name = url;
        size_t length = 0;
        for (; length < 1024 && url[length]; ++length)
            if (url[length] == '/' || url[length] == '\\')
                name = url + length + 1;
        if (length == 1024)
            return nullptr;
        const char *extension = std::strrchr(name, '.');
        if (extension && _stricmp(extension, ".gfx") && _stricmp(extension, ".swf"))
            return nullptr;
        if (!extension)
            extension = url + length;
        for (auto *allowed : names)
            if (static_cast<size_t>(extension - name) == std::strlen(allowed) &&
                !_strnicmp(name, allowed, extension - name))
                return definition;
    }
    __except (EXCEPTION_EXECUTE_HANDLER)
    {
        return nullptr;
    }
    return nullptr;
}

struct HudState
{
    void *movie{}, *definition{};
    RuntimePolicy::HudViewportState viewport;
};

thread_local std::array<HudState, 128> hudStates{};
thread_local size_t nextHudState = 0;

HudState &hudState(void *movie, void *definition)
{
    for (auto &state : hudStates)
        if (state.movie == movie && state.definition == definition)
            return state;
    auto &state = hudStates[nextHudState++ % hudStates.size()];
    state = {};
    state.movie = movie;
    state.definition = definition;
    return state;
}

RuntimePolicy::MovieViewport adjustHud(void *movie, void *definition, const RuntimePolicy::MovieViewport &viewport)
{
    auto &state = hudState(movie, definition).viewport;
    const auto adjusted = state.update(viewport, live.hudCenter.load(), live.hudScale.load(), live.hudInset.load());
    if (!hudCandidateLogged.exchange(true))
    {
        char msg[160];
        std::snprintf(msg, sizeof(msg), "HUD candidate: buffer %ux%u viewport %dx%d at %d,%d flags=%x scale=%.3f",
                      viewport.bufferWidth, viewport.bufferHeight, viewport.width, viewport.height,
                      viewport.left, viewport.top, viewport.flags, viewport.scale);
        log(msg);
    }
    if (state.active && !hudLogged.exchange(true))
    {
        char msg[160];
        std::snprintf(msg, sizeof(msg), "HUD viewport: %dx%d -> %dx%d at %d,%d (scale %.3f)", state.original.width,
                      state.original.height, adjusted.width, adjusted.height, adjusted.left, adjusted.top, adjusted.scale);
        log(msg);
    }
    if (!state.active && (live.hudCenter.load() || live.hudScale.load() != 100 || live.hudInset.load()))
    {
        static std::atomic<bool> skipped{false};
        if (!skipped.exchange(true))
            log("HUD viewport: native layout retained for an incompatible or unchanged viewport");
    }
    return adjusted;
}

void __fastcall onHudViewport(void *movie, void *, const RuntimePolicy::MovieViewport *viewport)
{
    if (viewport)
        if (auto *definition = hudMovieDefinition(movie))
        {
            const auto adjusted = adjustHud(movie, definition, *viewport);
            nativeSetViewport(movie, &adjusted);
            return;
        }
    nativeSetViewport(movie, viewport);
}

float __fastcall onHudAdvance(void *movie, void *, float delta, unsigned catchUp, bool capture)
{
    if (auto *definition = hudMovieDefinition(movie))
    {
        RuntimePolicy::MovieViewport current{};
        nativeGetViewport(movie, &current);
        const auto adjusted = adjustHud(movie, definition, current);
        if (!RuntimePolicy::SameViewport(current, adjusted))
            nativeSetViewport(movie, &adjusted);
    }
    return nativeAdvanceMovie(movie, delta, catchUp, capture);
}

bool installHudViewport(int edition)
{
    const auto &p = hudProfiles[edition - 1];
    constexpr BYTE setter[] = {0x55, 0x8b, 0xec, 0x83, 0xe4, 0xf0, 0x83, 0xec, 0x34, 0x53, 0x56, 0x8b, 0x75,
                               0x08, 0x8b, 0xd9, 0x8d, 0x43, 0x50, 0x8b, 0xd6, 0x57, 0xb9, 0x34, 0, 0, 0};
    const BYTE url[] = {0x8b, 0x41, p.urlOffset, 0x8b, 0x48, 0x0c, 0x8b, 0x51, 0x20, 0x8b,
                        0x42, 0x24, 0x83, 0xe0, 0xfc, 0x83, 0xc0, 0x08, 0xc3};
    constexpr BYTE getter[] = {0x8b, 0x41, 0x24, 0xc3};
    constexpr BYTE viewportGetter[] = {0x56, 0x57, 0x8b, 0x7c, 0x24, 0x0c, 0x8d, 0x71, 0x50, 0xb9,
                                       0x0d, 0, 0, 0, 0xf3, 0xa5, 0x5f, 0x5e, 0xc2, 0x04, 0};
    constexpr BYTE advance[] = {0x64, 0xa1, 0, 0, 0, 0, 0x6a, 0xff, 0x68};
    constexpr BYTE advanceReturn[] = {0xc2, 0x0c, 0};
    if (read32(p.movieTable + 52) != reinterpret_cast<U32>(base + p.viewportGetter) ||
        read32(p.movieTable + 96) != reinterpret_cast<U32>(base + p.advance) ||
        std::memcmp(base + p.viewportGetter, viewportGetter, sizeof(viewportGetter)) ||
        std::memcmp(base + p.advance, advance, sizeof(advance)) ||
        std::memcmp(base + p.advance + 75, advanceReturn, sizeof(advanceReturn)) ||
        read32(p.movieTable + 48) != reinterpret_cast<U32>(base + p.setter) ||
        read32(p.movieTable + 4) != reinterpret_cast<U32>(base + p.definitionGetter) ||
        read32(p.definitionTable + 48) != reinterpret_cast<U32>(base + p.urlGetter) ||
        std::memcmp(base + p.setter, setter, sizeof(setter)) || std::memcmp(base + p.urlGetter, url, sizeof(url)) ||
        std::memcmp(base + p.definitionGetter, getter, sizeof(getter)))
    {
        log("HUD viewport guards failed; retaining native layout");
        return false;
    }
    nativeSetViewport = reinterpret_cast<SetViewport>(base + p.setter);
    nativeGetViewport = reinterpret_cast<GetViewport>(base + p.viewportGetter);
    nativeAdvanceMovie = reinterpret_cast<AdvanceMovie>(base + p.advance);
    nativeMovieDefinition = reinterpret_cast<GetMovieDefinition>(base + p.definitionGetter);
    nativeMovieURL = reinterpret_cast<GetMovieURL>(base + p.urlGetter);
    hudMovieTable = reinterpret_cast<U32>(base + p.movieTable);
    hudDefinitionTable = reinterpret_cast<U32>(base + p.definitionTable);
    if (!write32(p.movieTable + 48, reinterpret_cast<U32>(onHudViewport)))
    {
        log("HUD viewport hook failed; retaining native layout");
        return false;
    }
    if (!write32(p.movieTable + 96, reinterpret_cast<U32>(onHudAdvance)))
    {
        write32(p.movieTable + 48, reinterpret_cast<U32>(nativeSetViewport));
        log("HUD update hook failed; retaining native layout");
        return false;
    }
    log("Live HUD viewport and movie update hooks installed");
    return true;
}

bool installSequelLogoPlayback(int edition)
{
    const auto &p = sequelLogos[edition - 2];
    const U32 image = reinterpret_cast<U32>(base);
    constexpr BYTE movCallback[] = {0xc7, 0x44, 0x24, 0x24};
    constexpr BYTE pollEntry[] = {0x83, 0xec, 0x0c, 0x55, 0x8b, 0xe9};
    constexpr BYTE frameCheck2[] = {0x8b, 0x86, 0x84, 0x03, 0x00, 0x00, 0x8b, 0x48, 0x0c, 0x3b, 0x48, 0x08};
    constexpr BYTE frameCheck3[] = {0x8b, 0x46, 0x44, 0x8b, 0x48, 0x0c, 0x3b, 0x48, 0x08};
    constexpr BYTE resetHandle2[] = {0xc7, 0x86, 0x84, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
    constexpr BYTE resetHandle3[] = {0xc7, 0x46, 0x44, 0x00, 0x00, 0x00, 0x00};
    const bool frameGuard = edition == 2 ?
        !std::memcmp(base + p.frameCheck, frameCheck2, sizeof(frameCheck2)) &&
        !std::memcmp(base + 0x2c1b74, resetHandle2, sizeof(resetHandle2)) :
        !std::memcmp(base + p.frameCheck, frameCheck3, sizeof(frameCheck3)) &&
        !std::memcmp(base + 0x27ed7e, resetHandle3, sizeof(resetHandle3));
    if (!frameGuard || !matchesCall(p.enqueueCall, p.enqueue) || !matchesCall(p.playCall, p.play) ||
        std::memcmp(base + p.pollOperand - 4, movCallback, sizeof(movCallback)) ||
        read32(p.pollOperand) != image + p.poll || std::memcmp(base + p.poll, pollEntry, sizeof(pollEntry)))
        return false;

    movieHandleOffset = p.handleOffset;
    originalEnqueueLogo = reinterpret_cast<EnqueueLogo>(base + p.enqueue);
    originalPlayLogo = reinterpret_cast<PlayLogo>(base + p.play);
    originalPollLogo = reinterpret_cast<PollLogo>(base + p.poll);
    const U32 sites[] = {p.enqueueCall + 1, p.playCall + 1, p.pollOperand};
    const U32 values[] = {reinterpret_cast<U32>(enqueueStartupLogo) - image - p.enqueueCall - 5,
                          reinterpret_cast<U32>(playStartupLogo) - image - p.playCall - 5,
                          reinterpret_cast<U32>(pollStartupLogo)};
    U32 previous[3]{};
    size_t done = 0;
    for (; done < std::size(sites); ++done)
    {
        previous[done] = read32(sites[done]);
        if (!write32(sites[done], values[done]))
            break;
    }
    if (done == std::size(sites))
        return true;
    while (done)
    {
        --done;
        write32(sites[done], previous[done]);
    }
    return false;
}

void skipStartupLogos(int edition)
{
    if (!cfg.skipLogos)
        return;
    if (edition != 1)
    {
        log(installSequelLogoPlayback(edition) ? "Native startup movie skipping enabled" :
                                               "Startup movie guard mismatch; using original playback");
        return;
    }
    constexpr LogoCase game1[] = {
        {0xadc654, 0xadc69a, 0x105b23c, 0, 0, 0xb8},
        {0xadc65e, 0xadc69a, 0x105b22c, 0, 0, 0xb8},
        {0xadc668, 0xadc69a, 0x105b224, 0xe806e8, 8, 0xb8}
    };
    const U32 image = reinterpret_cast<U32>(base);
    constexpr BYTE movss[] = {0xf3, 0x0f, 0x10, 0x05};
    constexpr BYTE continuation[] = {0xf3, 0x0f, 0x10, 0x0d};
    for (const auto &c : game1)
    {
        const U32 name = c.entry + c.nameOffset;
        if (base[name] != c.nameOpcode || read32(name + 1) != image + c.logo ||
            (c.constant && (std::memcmp(base + c.entry, movss, sizeof(movss)) ||
                            read32(c.entry + 4) != image + c.constant)) ||
            std::memcmp(base + c.next, continuation, sizeof(continuation)))
        {
            log("Startup logo patch skipped: unexpected instruction");
            return;
        }
    }
    std::array<std::array<BYTE, 8>, std::size(game1)> previous{};
    size_t done = 0;
    for (; done < std::size(game1); ++done)
    {
        const auto &c = game1[done];
        const size_t length = c.constant ? 8 : 5;
        std::memcpy(previous[done].data(), base + c.entry, length);
        BYTE jump[] = {0xe9, 0, 0, 0, 0, 0x90, 0x90, 0x90};
        const U32 displacement = c.next - c.entry - 5;
        std::memcpy(jump + 1, &displacement, sizeof(displacement));
        if (!writeMemory(base + c.entry, jump, length))
            break;
    }
    if (done != std::size(game1))
    {
        while (done)
        {
            --done;
            const auto &c = game1[done];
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

BOOL adjustClientRect(RECT *rect, DWORD style, BOOL menu, DWORD exStyle, HMONITOR monitor)
{
    if (cfg.dpi == 2)
    {
        using MonitorDPI = HRESULT(WINAPI *)(HMONITOR, int, UINT *, UINT *);
        using AdjustDPI = BOOL(WINAPI *)(LPRECT, DWORD, BOOL, DWORD, UINT);
        auto user = GetModuleHandleW(L"user32.dll");
        auto adjust = reinterpret_cast<AdjustDPI>(GetProcAddress(user, "AdjustWindowRectExForDpi"));
        auto shcore = LoadLibraryExW(L"shcore.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (shcore)
        {
            auto get = reinterpret_cast<MonitorDPI>(GetProcAddress(shcore, "GetDpiForMonitor"));
            UINT x = 96, y = 96;
            const bool valid = get && SUCCEEDED(get(monitor, 0, &x, &y));
            FreeLibrary(shcore);
            if (valid && adjust && adjust(rect, style, menu, exStyle, x))
                return TRUE;
        }
    }
    return AdjustWindowRectEx(rect, style, menu, exStyle);
}

void adjustWindow(HWND wnd, HMONITOR mon, const D3DPRESENT_PARAMETERS &p)
{
    if (desktopModeOverride.load() >= 0)
        return;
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
        adjustClientRect(&client, static_cast<DWORD>(style), GetMenu(wnd) != nullptr,
                         static_cast<DWORD>(GetWindowLongPtrW(wnd, GWL_EXSTYLE)), mon);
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
    const auto window = effectiveWindow();
    const U32 size = desktopSizeOverride.load();
    if (size)
    {
        p.BackBufferWidth = size >> 16;
        p.BackBufferHeight = size & 0xffff;
        changed = true;
    }
    else if (cfg.width && cfg.height)
    {
        p.BackBufferWidth = cfg.width;
        p.BackBufferHeight = cfg.height;
        changed = true;
    }
    if (window == Window::Windowed || window == Window::Borderless)
    {
        p.Windowed = TRUE;
        p.FullScreen_RefreshRateInHz = 0;
        changed = true;
    }
    if (window == Window::Borderless && !size)
    {
        RECT r = monitorRect(mon);
        p.BackBufferWidth = r.right - r.left;
        p.BackBufferHeight = r.bottom - r.top;
    }
    if (window == Window::Exclusive)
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
    const int vsync = live.vsync.load();
    if (vsync != -1)
    {
        p.PresentationInterval = vsync ? D3DPRESENT_INTERVAL_ONE : D3DPRESENT_INTERVAL_IMMEDIATE;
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

struct FrameWaitTimer
{
    HANDLE timer = nullptr;

    FrameWaitTimer()
    {
        constexpr DWORD highResolution = 0x2;
        timer = CreateWaitableTimerExW(nullptr, nullptr, highResolution, TIMER_MODIFY_STATE | SYNCHRONIZE);
    }

    ~FrameWaitTimer()
    {
        if (timer)
            CloseHandle(timer);
    }

    bool wait(double ms)
    {
        if (!timer || ms <= 2.0)
            return false;
        LARGE_INTEGER due{};
        due.QuadPart = -static_cast<LONGLONG>((ms - 0.75) * 10000.0);
        if (!SetWaitableTimer(timer, &due, 0, nullptr, nullptr, FALSE))
            return false;
        const DWORD result = WaitForSingleObject(timer, static_cast<DWORD>(ms + 5.0));
        if (result == WAIT_FAILED)
        {
            CloseHandle(timer);
            timer = nullptr;
            return false;
        }
        return true;
    }
};

void pace(bool foreground)
{
    const int cap = RuntimePolicy::EffectiveCap(live.fps.load(), live.backgroundFPS.load(), foreground);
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
    const LONGLONG period = freq.QuadPart / cap;
    const auto target = RuntimePolicy::FrameDeadline(last.QuadPart, now.QuadPart, period);
    while (now.QuadPart < target)
    {
        const double ms = 1000.0 * (target - now.QuadPart) / freq.QuadPart;
        if (ms > 2.0)
        {
            static thread_local FrameWaitTimer timer;
            if (!timer.wait(ms))
                Sleep(static_cast<DWORD>(ms - 1.0));
        }
        else
            SwitchToThread();
        QueryPerformanceCounter(&now);
    }
    last.QuadPart = RuntimePolicy::FrameAnchor(target, now.QuadPart, period);
}

thread_local FpsOverlay::Counter fpsCounter;

const std::array<U32, FpsOverlay::Width * FpsOverlay::Height> &counterPixels()
{
    static thread_local unsigned previous = ~0u;
    static thread_local std::array<U32, FpsOverlay::Width * FpsOverlay::Height> pixels{};
    if (previous != fpsCounter.value)
    {
        previous = fpsCounter.value;
        pixels = FpsOverlay::bitmap(previous);
    }
    return pixels;
}

void reportCounter(bool success)
{
    static std::atomic<bool> reported{false}, failed{false};
    if (success && !reported.exchange(true))
        log("FPS overlay submitted to backbuffer");
    else if (!success && !failed.exchange(true))
        log("FPS overlay: unsupported backbuffer or copy failed; presentation unchanged");
}

void drawCounter9(IDirect3DDevice9 *device)
{
    if (!fpsCounter.active)
        return;
    IDirect3DSurface9 *back{};
    IDirect3DSurface9 *source{};
    D3DSURFACE_DESC desc{};
    bool success = false;
    if (SUCCEEDED(device->GetBackBuffer(0, 0, D3DBACKBUFFER_TYPE_MONO, &back)) && back &&
        SUCCEEDED(back->GetDesc(&desc)) && desc.MultiSampleType == D3DMULTISAMPLE_NONE &&
        (desc.Format == D3DFMT_X8R8G8B8 || desc.Format == D3DFMT_A8R8G8B8) &&
        desc.Width >= FpsOverlay::Width + FpsOverlay::Margin && desc.Height >= FpsOverlay::Height + FpsOverlay::Margin &&
        SUCCEEDED(device->CreateOffscreenPlainSurface(FpsOverlay::Width, FpsOverlay::Height, desc.Format,
                                                       D3DPOOL_SYSTEMMEM, &source, nullptr)) && source)
    {
        D3DLOCKED_RECT locked{};
        if (SUCCEEDED(source->LockRect(&locked, nullptr, 0)))
        {
            const auto &pixels = counterPixels();
            const bool valid = locked.pBits && locked.Pitch >= FpsOverlay::Width * static_cast<int>(sizeof(U32));
            for (int y = 0; valid && y < FpsOverlay::Height; ++y)
                std::memcpy(static_cast<BYTE *>(locked.pBits) + y * locked.Pitch,
                            pixels.data() + y * FpsOverlay::Width, FpsOverlay::Width * sizeof(U32));
            if (SUCCEEDED(source->UnlockRect()) && valid)
            {
                POINT target{FpsOverlay::Margin, FpsOverlay::Margin};
                success = SUCCEEDED(device->UpdateSurface(source, nullptr, back, &target));
            }
        }
    }
    if (source)
        source->Release();
    if (back)
        back->Release();
    reportCounter(success);
}

void drawCounter11(IDXGISwapChain *chain)
{
    if (!fpsCounter.active)
        return;
    ID3D11Texture2D *back{};
    ID3D11Device *device{};
    ID3D11DeviceContext *context{};
    D3D11_TEXTURE2D_DESC desc{};
    bool success = false;
    using BufferGetter = HRESULT(WINAPI *)(IDXGISwapChain *, UINT, REFIID, void **);
    const auto getBuffer = original<BufferGetter>(chain, 9);
    const auto hr = getBuffer ? getBuffer(chain, 0, __uuidof(ID3D11Texture2D), reinterpret_cast<void **>(&back)) :
                               chain->GetBuffer(0, __uuidof(ID3D11Texture2D), reinterpret_cast<void **>(&back));
    if (SUCCEEDED(hr) && back)
    {
        back->GetDesc(&desc);
        if (desc.SampleDesc.Count == 1 && desc.Usage == D3D11_USAGE_DEFAULT &&
            desc.Width >= FpsOverlay::Width + FpsOverlay::Margin && desc.Height >= FpsOverlay::Height + FpsOverlay::Margin &&
            (desc.Format == DXGI_FORMAT_R8G8B8A8_UNORM || desc.Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB ||
             desc.Format == DXGI_FORMAT_B8G8R8A8_UNORM || desc.Format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB ||
             desc.Format == DXGI_FORMAT_B8G8R8X8_UNORM || desc.Format == DXGI_FORMAT_B8G8R8X8_UNORM_SRGB))
        {
            back->GetDevice(&device);
            if (device)
                device->GetImmediateContext(&context);
            if (context)
            {
                const UINT x = FpsOverlay::Margin, y = FpsOverlay::Margin;
                const D3D11_BOX box{x, y, 0, x + FpsOverlay::Width, y + FpsOverlay::Height, 1};
                context->UpdateSubresource(back, 0, &box, counterPixels().data(), FpsOverlay::Width * sizeof(U32), 0);
                success = true;
            }
        }
    }
    if (context)
        context->Release();
    if (device)
        device->Release();
    if (back)
        back->Release();
    reportCounter(success);
}

struct PresentGuard
{
    bool outer;

    PresentGuard() : outer(depth++ == 0)
    {
        if (outer)
        {
            refreshLive();
            fpsCounter.enable(live.counter.load());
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
        presentedFrames.fetch_add(1, std::memory_order_relaxed);
        DisplayRecovery::Presented(gameWindow);
        static thread_local ULONGLONG start = 0;
        static thread_local unsigned frames = 0;
        const auto now = GetTickCount64();
        if (!start)
            start = now;
        ++frames;
        fpsCounter.presented(now);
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
    if (g.outer)
        drawCounter9(d);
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
    if (g.outer)
        drawCounter9(d);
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
    {
        const auto hr = f(d, pp);
        if (SUCCEEDED(hr))
            recordRenderSize9(d);
        return hr;
    }
    auto hr = f(d, &p);
    if (FAILED(hr))
    {
        log("Reset override failed; retrying original parameters");
        hr = f(d, pp);
        if (SUCCEEDED(hr))
            recordRenderSize9(d);
        return hr;
    }
    *pp = p;
    adjustWindow(w, mon, p);
    recordRenderSize9(d);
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
    {
        const auto hr = f(d, pp, old);
        if (SUCCEEDED(hr))
            recordRenderSize9(d);
        return hr;
    }
    auto m = exMode(p, old);
    auto hr = f(d, &p, p.Windowed ? nullptr : &m);
    if (FAILED(hr))
    {
        log("ResetEx override failed; retrying original parameters");
        hr = f(d, pp, old);
        if (SUCCEEDED(hr))
            recordRenderSize9(d);
        return hr;
    }
    *pp = p;
    adjustWindow(w, mon, p);
    recordRenderSize9(d);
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
        recordRenderSize9(*out);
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
        recordRenderSize9(*out);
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

constexpr U32 windowConfigurationCall11 = 0x7a902;
constexpr U32 windowConfigurationRva11 = 0x45be0;
constexpr U32 windowStyleAdjust11 = 0x7a94b;
constexpr U32 windowStyleCreate11 = 0x7a9ad;
constexpr U32 focusFullscreen11 = 0x7c6f4;
constexpr U32 fullscreenToggle11 = 0x3e941;
constexpr U32 startupPosition11 = 0x7a23c;
constexpr U32 initialWindowed11 = 0x79edf;

using WindowConfiguration11 = void(__thiscall *)(BYTE *);
WindowConfiguration11 nativeWindowConfiguration11{};
bool nativeDesktopMode11 = false;
wchar_t diagnosticPath11[32768]{};
volatile LONG exceptionCount11 = 0;
std::atomic<size_t> traceBytes11{0};
bool traceReady11 = false;

bool traceBudget11(size_t count)
{
    size_t used = traceBytes11.load(std::memory_order_relaxed);
    while (used <= logLimit && count <= logLimit - used)
    {
        if (traceBytes11.compare_exchange_weak(used, used + count, std::memory_order_relaxed))
            return true;
    }
    return false;
}

void trace11(const char *message)
{
    if (!traceReady11)
        return;
    char line[512];
    const int count = std::snprintf(line, sizeof(line), "%llu T%lu %s\r\n",
                                    static_cast<unsigned long long>(GetTickCount64()), GetCurrentThreadId(), message);
    if (count <= 0)
        return;
    const auto length = static_cast<DWORD>(std::min<int>(count, sizeof(line) - 1));
    if (!traceBudget11(length))
        return;
    HANDLE file = CreateFileW(diagnosticPath11, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        return;
    DWORD written{};
    WriteFile(file, line, length, &written, nullptr);
    CloseHandle(file);
}

LONG CALLBACK exception11(EXCEPTION_POINTERS *info)
{
    if (!info || !info->ExceptionRecord || !info->ContextRecord)
        return EXCEPTION_CONTINUE_SEARCH;
    const auto *record = info->ExceptionRecord;
    if (record->ExceptionCode != EXCEPTION_ACCESS_VIOLATION &&
        record->ExceptionCode != EXCEPTION_ILLEGAL_INSTRUCTION &&
        record->ExceptionCode != EXCEPTION_INT_DIVIDE_BY_ZERO)
        return EXCEPTION_CONTINUE_SEARCH;
    if (InterlockedIncrement(&exceptionCount11) > 16)
        return EXCEPTION_CONTINUE_SEARCH;
    MEMORY_BASIC_INFORMATION memory{};
    const bool found = VirtualQuery(record->ExceptionAddress, &memory, sizeof(memory)) != 0;
    char module[MAX_PATH]{};
    if (found)
        GetModuleFileNameA(static_cast<HMODULE>(memory.AllocationBase), module, MAX_PATH);
    module[MAX_PATH - 1] = '\0';
    const char *name = std::strrchr(module, '\\');
    name = name ? name + 1 : module;
    const auto offset = found ? reinterpret_cast<U32>(record->ExceptionAddress) -
                               reinterpret_cast<U32>(memory.AllocationBase) : 0;
    char text[400];
    std::snprintf(text, sizeof(text), "Exception %08lx module=%s RVA=%08x", record->ExceptionCode, name, offset);
    trace11(text);
    return EXCEPTION_CONTINUE_SEARCH;
}

void initializeTrace11(bool enable)
{
    const auto path = std::filesystem::path(ini).parent_path() / L"InfinityFix-DI3-display.log";
    if (path.native().size() >= std::size(diagnosticPath11))
        return;
    std::wmemcpy(diagnosticPath11, path.c_str(), path.native().size() + 1);
    if (!enable && GetFileAttributesW(diagnosticPath11) == INVALID_FILE_ATTRIBUTES)
        return;
    HANDLE file = CreateFileW(diagnosticPath11, GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_ALWAYS,
                              FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        return;
    CloseHandle(file);
    traceBytes11.store(0, std::memory_order_relaxed);
    traceReady11 = enable;
    if (enable)
    {
        trace11("DI3 display diagnostics: native initialization retained");
        AddVectoredExceptionHandler(0, exception11);
    }
}

DWORD desktopStyle11()
{
    return cfg.window == Window::Borderless ? WS_POPUP | WS_VISIBLE : WS_OVERLAPPEDWINDOW | WS_VISIBLE;
}

void __fastcall configureWindow11(BYTE *owner, void *)
{
    nativeWindowConfiguration11(owner);
    if (!owner)
        return;

    const bool borderless = cfg.window == Window::Borderless;
    const HMONITOR monitor = selectedMonitor(MonitorFromPoint(POINT{0, 0}, MONITOR_DEFAULTTOPRIMARY));
    const RECT area = monitorRect(monitor, !borderless);
    RECT frame{};
    if (cfg.dpi == 2)
        adjustClientRect(&frame, desktopStyle11(), FALSE, 0, monitor);
    else
        AdjustWindowRect(&frame, desktopStyle11(), FALSE);

    U32 nativeWidth{}, nativeHeight{};
    std::memcpy(&nativeWidth, owner + 0x3c, sizeof(nativeWidth));
    std::memcpy(&nativeHeight, owner + 0x40, sizeof(nativeHeight));
    const LONG availableWidth = std::max<LONG>(1, area.right - area.left - (frame.right - frame.left));
    const LONG availableHeight = std::max<LONG>(1, area.bottom - area.top - (frame.bottom - frame.top));
    const auto size = RuntimePolicy::DesktopSize(borderless, cfg.width ? cfg.width : nativeWidth,
                                                 cfg.height ? cfg.height : nativeHeight,
                                                 availableWidth, availableHeight);
    const LONG width = static_cast<LONG>(size.width);
    const LONG height = static_cast<LONG>(size.height);
    const LONG x = area.left + (availableWidth - width) / 2;
    const LONG y = area.top + (availableHeight - height) / 2;

    owner[0x30] = 0;
    std::memcpy(owner + 0x34, &x, sizeof(x));
    std::memcpy(owner + 0x38, &y, sizeof(y));
    std::memcpy(owner + 0x3c, &width, sizeof(width));
    std::memcpy(owner + 0x40, &height, sizeof(height));

    char msg[192];
    std::snprintf(msg, sizeof(msg), "Native %s configuration: %ldx%ld at %ld,%ld, style=0x%08lx",
                  borderless ? "borderless" : "windowed", width, height, x, y, desktopStyle11());
    trace11(msg);
    log(msg);
}

BOOL WINAPI positionWindow11(HWND window, HWND after, int x, int y, int width, int height, UINT flags)
{
    RECT client{}, outer{};
    const bool ready = GetClientRect(window, &client) && GetWindowRect(window, &outer);
    if (ready && client.right - client.left == width && client.bottom - client.top == height)
        flags |= SWP_NOSIZE;
    else if (ready && !(flags & SWP_NOSIZE))
    {
        width += (outer.right - outer.left) - (client.right - client.left);
        height += (outer.bottom - outer.top) - (client.bottom - client.top);
    }
    char msg[160];
    std::snprintf(msg, sizeof(msg), "Native startup SetWindowPos begin %d,%d %dx%d flags=%x", x, y, width, height, flags);
    trace11(msg);
    const BOOL result = SetWindowPos(window, after, x, y, width, height, flags);
    std::snprintf(msg, sizeof(msg), "Native startup SetWindowPos end result=%d", result);
    trace11(msg);
    return result;
}

constexpr U32 focusMinimize11 = 0x7c6e0;
constexpr U32 focusRestoreCall11 = 0x7c6f8;
constexpr U32 focusReleaseCall11 = 0x7c705;
constexpr U32 nativeFocusTransition11 = 0x7c590;

BOOL WINAPI focusShowWindow11(HWND window, int command)
{
    if (nativeDesktopMode11 && command == SW_MINIMIZE)
    {
        static std::atomic<bool> reported{false};
        if (!reported.exchange(true))
            trace11("Desktop focus poll: automatic minimize suppressed");
        return IsWindowVisible(window);
    }
    return ShowWindow(window, command);
}

using NativeFocusTransition11 = void(__thiscall *)(BYTE *, int, int);

void __fastcall focusTransition11(BYTE *owner, void *, int fullscreen, int restore)
{
    auto native = reinterpret_cast<NativeFocusTransition11>(base + nativeFocusTransition11);
    if (!nativeDesktopMode11 || !owner)
    {
        native(owner, fullscreen, restore);
        return;
    }
    IDXGISwapChain *chain{};
    std::memcpy(&chain, owner + 4, sizeof(chain));
    BOOL exclusive = TRUE;
    if (chain && SUCCEEDED(chain->GetFullscreenState(&exclusive, nullptr)) && !exclusive)
    {
        const U32 idle = 0;
        std::memcpy(owner + 0x64, &idle, sizeof(idle));
        static std::atomic<bool> reported{false};
        if (!reported.exchange(true))
            trace11("Desktop focus poll: redundant windowed transition suppressed");
        return;
    }
    trace11("Desktop focus poll: native transition begin");
    native(owner, 0, restore);
    trace11("Desktop focus poll: native transition end");
}

struct DisplayPatch11
{
    U32 rva;
    size_t size;
    std::array<BYTE, 7> original;
    std::array<BYTE, 7> replacement;
};

bool installNativeDesktopMode11()
{
    constexpr BYTE configurationEntry[] = {0x83, 0xec, 0x14, 0x56};
    constexpr BYTE windowEntry[] = {0x83, 0xec, 0x3c, 0x53, 0x56, 0x8b, 0xf1};
    constexpr BYTE focusRequest[] = {0x6a, 0x01, 0x6a, 0x01, 0x8b, 0xce};
    constexpr BYTE resizeEntry[] = {0x51, 0x50, 0xff, 0xd2};
    constexpr BYTE nativeWindowBranch[] = {0x75, 0x2f};
    constexpr BYTE focusReset[] = {0xc7, 0x46, 0x64, 0x00, 0x00, 0x00, 0x00};
    constexpr BYTE zeroDescriptor[] = {0x6a, 0x3c, 0x33, 0xed, 0x8d, 0x84, 0x24, 0x90, 0x00, 0x00, 0x00,
                                       0x55, 0x50};
    if (!matchesCall(windowConfigurationCall11, windowConfigurationRva11) ||
        !matchesCall(fullscreenToggle11, 0x7af10) || !matchesCall(focusRestoreCall11, nativeFocusTransition11) ||
        !matchesCall(focusReleaseCall11, nativeFocusTransition11) || !matchesCall(0x7a537, 0x79e50) ||
        std::memcmp(base + 0x7c66d, focusReset, sizeof(focusReset)) ||
        base[focusMinimize11] != 0xff || base[focusMinimize11 + 1] != 0x15 ||
        read32(focusMinimize11 + 2) != reinterpret_cast<U32>(base) + 0x16e32f4 ||
        !matchesCall(0x79f55, 0xeb97bf) || !matchesCall(0x79ea9, 0xeba830) ||
        std::memcmp(base + 0x79e66, zeroDescriptor, sizeof(zeroDescriptor)) ||
        std::memcmp(base + windowConfigurationRva11, configurationEntry, sizeof(configurationEntry)) ||
        std::memcmp(base + 0x7a880, windowEntry, sizeof(windowEntry)) ||
        std::memcmp(base + 0x7c6f2, focusRequest, sizeof(focusRequest)) ||
        std::memcmp(base + 0x79fb4, resizeEntry, sizeof(resizeEntry)) ||
        std::memcmp(base + 0x7a213, nativeWindowBranch, sizeof(nativeWindowBranch)) ||
        base[startupPosition11] != 0xff || base[startupPosition11 + 1] != 0x15 ||
        read32(startupPosition11 + 2) != reinterpret_cast<U32>(base) + 0x16e3368 ||
        base[windowStyleAdjust11 - 1] != 0x68 || base[windowStyleCreate11 - 1] != 0x68)
        return false;

    const DWORD style = desktopStyle11();
    const U32 displacement = reinterpret_cast<U32>(configureWindow11) -
                             reinterpret_cast<U32>(base) - windowConfigurationCall11 - 5;
    const U32 positionDisplacement = reinterpret_cast<U32>(positionWindow11) -
                                     reinterpret_cast<U32>(base) - startupPosition11 - 5;
    DisplayPatch11 patches[] = {
        {windowConfigurationCall11, 5, {0xe8, 0xd9, 0xb2, 0xfc, 0xff}, {0xe8}},
        {windowStyleAdjust11, 4, {0x00, 0x00, 0xcf, 0x10}, {}},
        {windowStyleCreate11, 4, {0x00, 0x00, 0xcf, 0x10}, {}},
        {startupPosition11, 6, {0xff, 0x15}, {0xe8, 0, 0, 0, 0, 0x90}},
        {initialWindowed11, 7, {0x89, 0xac, 0x24, 0xc8, 0x00, 0x00, 0x00},
                              {0xff, 0x84, 0x24, 0xc8, 0x00, 0x00, 0x00}},
        {focusFullscreen11, 2, {0x6a, 0x01}, {0x6a, 0x00}},
        {focusMinimize11, 6, {0xff, 0x15}, {0xe8, 0, 0, 0, 0, 0x90}},
        {focusRestoreCall11, 5, {0xe8, 0x93, 0xfe, 0xff, 0xff}, {0xe8}},
        {focusReleaseCall11, 5, {0xe8, 0x86, 0xfe, 0xff, 0xff}, {0xe8}},
        {fullscreenToggle11, 5, {0xe8, 0xca, 0xc5, 0x03, 0x00}, {0x90, 0x90, 0x90, 0x90, 0x90}}
    };
    const U32 positionIat = reinterpret_cast<U32>(base) + 0x16e3368;
    std::memcpy(patches[0].replacement.data() + 1, &displacement, sizeof(displacement));
    std::memcpy(patches[1].replacement.data(), &style, sizeof(style));
    std::memcpy(patches[2].replacement.data(), &style, sizeof(style));
    std::memcpy(patches[3].original.data() + 2, &positionIat, sizeof(positionIat));
    std::memcpy(patches[3].replacement.data() + 1, &positionDisplacement, sizeof(positionDisplacement));
    for (auto &patch : patches)
    {
        if (patch.rva == focusMinimize11)
        {
            const U32 iat = reinterpret_cast<U32>(base) + 0x16e32f4;
            const U32 offset = reinterpret_cast<U32>(focusShowWindow11) - reinterpret_cast<U32>(base) - patch.rva - 5;
            std::memcpy(patch.original.data() + 2, &iat, sizeof(iat));
            std::memcpy(patch.replacement.data() + 1, &offset, sizeof(offset));
        }
        else if (patch.rva == focusRestoreCall11 || patch.rva == focusReleaseCall11)
        {
            const U32 offset = reinterpret_cast<U32>(focusTransition11) - reinterpret_cast<U32>(base) - patch.rva - 5;
            std::memcpy(patch.replacement.data() + 1, &offset, sizeof(offset));
        }
    }

    for (const auto &patch : patches)
        if (std::memcmp(base + patch.rva, patch.original.data(), patch.size))
            return false;

    nativeWindowConfiguration11 = reinterpret_cast<WindowConfiguration11>(base + windowConfigurationRva11);
    size_t done = 0;
    for (; done < std::size(patches); ++done)
    {
        const auto &patch = patches[done];
        if (!writeMemory(base + patch.rva, patch.replacement.data(), patch.size))
            break;
    }
    if (done == std::size(patches))
        return true;
    while (done)
    {
        const auto &patch = patches[--done];
        writeMemory(base + patch.rva, patch.original.data(), patch.size);
    }
    return false;
}

struct MovieTrace11
{
    unsigned calls = 0;
    ULONGLONG last = 0;

    bool sample()
    {
        const auto now = GetTickCount64();
        if (calls < 6 || now - last >= 2000)
        {
            if (calls < 6)
                ++calls;
            last = now;
            return true;
        }
        return false;
    }
};

bool __fastcall traceMoviePump11(void *self, void *)
{
    static thread_local MovieTrace11 rate;
    const bool sample = rate.sample();
    if (sample)
        trace11("Movie message pump begin");
    const auto result = reinterpret_cast<bool(__thiscall *)(void *)>(base + 0x7a7f0)(self);
    if (sample)
        trace11("Movie message pump end");
    return result;
}

void __fastcall traceMovieDecode11(void *self, void *)
{
    static thread_local MovieTrace11 rate;
    const bool sample = rate.sample();
    if (sample)
        trace11("Movie decode and advance begin");
    reinterpret_cast<void(__thiscall *)(void *)>(base + 0x27db10)(self);
    if (sample)
        trace11("Movie decode and advance end");
}

void __cdecl traceMovieSubmit11()
{
    static thread_local MovieTrace11 rate;
    const bool sample = rate.sample();
    if (sample)
        trace11("Movie renderer submit begin");
    reinterpret_cast<void(__cdecl *)()>(base + 0x7f0a0)();
    if (sample)
        trace11("Movie renderer submit end");
}

void __fastcall traceMovieFocus11(void *self, void *)
{
    static thread_local MovieTrace11 rate;
    const bool sample = rate.sample();
    if (sample)
        trace11("Movie focus update begin");
    reinterpret_cast<void(__thiscall *)(void *)>(base + 0x7c690)(self);
    if (sample)
        trace11("Movie focus update end");
}

int WINAPI traceMovieWait11(const BYTE *handle)
{
    static thread_local MovieTrace11 rate;
    const bool sample = rate.sample();
    if (sample)
        trace11("BinkWait begin");
    const int result = reinterpret_cast<int(WINAPI *)(const BYTE *)>(read32(0x16e34b8))(handle);
    if (sample)
    {
        char msg[100];
        U32 frame = 0;
        if (handle)
            std::memcpy(&frame, handle + 0xc, sizeof(frame));
        std::snprintf(msg, sizeof(msg), "BinkWait end result=%d frame=%u", result, frame);
        trace11(msg);
    }
    return result;
}

bool installMovieTrace11()
{
    constexpr U32 waitSite = 0x27ece4;
    if (base[waitSite] != 0xff || base[waitSite + 1] != 0x15 ||
        read32(waitSite + 2) != reinterpret_cast<U32>(base) + 0x16e34b8)
        return false;
    struct Call
    {
        U32 site, target, replacement;
    };
    const Call calls[] = {
        {0x27ec99, 0x7a7f0, reinterpret_cast<U32>(traceMoviePump11)},
        {0x27ed04, 0x27db10, reinterpret_cast<U32>(traceMovieDecode11)},
        {0x27ed27, 0x7f0a0, reinterpret_cast<U32>(traceMovieSubmit11)},
        {0x27ed44, 0x7c690, reinterpret_cast<U32>(traceMovieFocus11)}
    };
    for (const auto &call : calls)
        if (!matchesCall(call.site, call.target))
            return false;
    size_t done = 0;
    for (; done < std::size(calls); ++done)
    {
        const auto &call = calls[done];
        if (!write32(call.site + 1, call.replacement - reinterpret_cast<U32>(base) - call.site - 5))
            break;
    }
    if (done == std::size(calls))
    {
        BYTE code[] = {0xe8, 0, 0, 0, 0, 0x90};
        const U32 offset = reinterpret_cast<U32>(traceMovieWait11) - reinterpret_cast<U32>(base) - waitSite - 5;
        std::memcpy(code + 1, &offset, sizeof(offset));
        if (writeMemory(base + waitSite, code, sizeof(code)))
            return true;
    }
    while (done)
    {
        const auto &call = calls[--done];
        write32(call.site + 1, call.target - call.site - 5);
    }
    return false;
}

using Create11 = decltype(&D3D11CreateDeviceAndSwapChain);
Create11 real11 = nullptr;
using Present11 = HRESULT(WINAPI *)(IDXGISwapChain *, UINT, UINT);

HRESULT WINAPI onPresent11(IDXGISwapChain *sc, UINT interval, UINT flags)
{
    auto f = original<Present11>(sc, 8);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    static thread_local MovieTrace11 rate;
    const bool sample = nativeDesktopMode11 && rate.sample();
    if (sample)
    {
        char msg[100];
        std::snprintf(msg, sizeof(msg), "Present entry interval=%u flags=%x", interval, flags);
        trace11(msg);
    }
    if (flags & DXGI_PRESENT_TEST)
    {
        const auto hr = f(sc, interval, flags);
        if (sample)
        {
            char msg[100];
            std::snprintf(msg, sizeof(msg), "Present test end HRESULT=%08lx", static_cast<unsigned long>(hr));
            trace11(msg);
        }
        return hr;
    }
    PresentGuard g;
    if (sample)
        trace11("Present pacing and focus tick returned");
    const int vsync = live.vsync.load();
    if (vsync != -1)
    {
        interval = vsync ? 1u : 0u;
        if (interval)
            flags &= ~0x200u;
    }
    static std::atomic<bool> firstCall{false};
    if (nativeDesktopMode11 && g.outer && !firstCall.exchange(true))
        trace11("First Present begin");
    if (sample)
    {
        char msg[100];
        std::snprintf(msg, sizeof(msg), "Present native call interval=%u flags=%x", interval, flags);
        trace11(msg);
    }
    if (g.outer)
        drawCounter11(sc);
    auto hr = f(sc, interval, flags);
    if (sample)
    {
        char msg[100];
        std::snprintf(msg, sizeof(msg), "Present native return HRESULT=%08lx", static_cast<unsigned long>(hr));
        trace11(msg);
    }
    if (nativeDesktopMode11 && g.outer)
    {
        static std::atomic<bool> firstPresent{false}, firstFailure{false};
        if (hr == S_OK && !firstPresent.exchange(true))
        {
            log("D3D11 desktop mode: first successful presentation");
            trace11("First successful Present");
        }
        else if (FAILED(hr) && !firstFailure.exchange(true))
        {
            char msg[96];
            std::snprintf(msg, sizeof(msg), "D3D11 desktop presentation failed: 0x%08lx", static_cast<unsigned long>(hr));
            log(msg);
            trace11(msg);
        }
    }
    g.record(hr);
    if (sample)
        trace11("Present hook return");
    return hr;
}

using Fullscreen11 = HRESULT(WINAPI *)(IDXGISwapChain *, BOOL, IDXGIOutput *);
using ResizeBuffers11 = HRESULT(WINAPI *)(IDXGISwapChain *, UINT, UINT, UINT, DXGI_FORMAT, UINT);
using ResizeTarget11 = HRESULT(WINAPI *)(IDXGISwapChain *, const DXGI_MODE_DESC *);
using GetBuffer11 = HRESULT(WINAPI *)(IDXGISwapChain *, UINT, REFIID, void **);

void traceResult11(const char *operation, HRESULT hr)
{
    char msg[128];
    std::snprintf(msg, sizeof(msg), "%s end HRESULT=%08lx", operation, static_cast<unsigned long>(hr));
    trace11(msg);
}

HRESULT WINAPI traceFullscreen11(IDXGISwapChain *sc, BOOL fullscreen, IDXGIOutput *output)
{
    auto f = original<Fullscreen11>(sc, 10);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    trace11(fullscreen ? "SetFullscreenState(TRUE) begin" : "SetFullscreenState(FALSE) begin");
    const auto hr = f(sc, fullscreen, output);
    traceResult11("SetFullscreenState", hr);
    if (SUCCEEDED(hr))
        renderWindowed = fullscreen == FALSE;
    return hr;
}

HRESULT WINAPI traceResizeBuffers11(IDXGISwapChain *sc, UINT count, UINT w, UINT h, DXGI_FORMAT format, UINT flags)
{
    auto f = original<ResizeBuffers11>(sc, 13);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    char msg[128];
    std::snprintf(msg, sizeof(msg), "ResizeBuffers begin count=%u %ux%u format=%u flags=%x", count, w, h,
                  static_cast<UINT>(format), flags);
    trace11(msg);
    const auto hr = f(sc, count, w, h, format, flags);
    traceResult11("ResizeBuffers", hr);
    if (SUCCEEDED(hr))
        recordRenderSize11(sc);
    return hr;
}

HRESULT WINAPI traceResizeTarget11(IDXGISwapChain *sc, const DXGI_MODE_DESC *desc)
{
    auto f = original<ResizeTarget11>(sc, 14);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    char msg[128];
    if (desc)
    {
        std::snprintf(msg, sizeof(msg), "ResizeTarget begin %ux%u refresh=%u/%u format=%u", desc->Width, desc->Height,
                      desc->RefreshRate.Numerator, desc->RefreshRate.Denominator, static_cast<UINT>(desc->Format));
        trace11(msg);
    }
    else
        trace11("ResizeTarget begin null descriptor");
    const auto hr = f(sc, desc);
    traceResult11("ResizeTarget", hr);
    return hr;
}

HRESULT WINAPI traceGetBuffer11(IDXGISwapChain *sc, UINT index, REFIID iid, void **out)
{
    auto f = original<GetBuffer11>(sc, 9);
    if (!f)
        return DXGI_ERROR_INVALID_CALL;
    trace11("GetBuffer begin");
    const auto hr = f(sc, index, iid, out);
    traceResult11("GetBuffer", hr);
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
    if (!nativeDesktopMode11 && cfg.width && cfg.height)
    {
        d.BufferDesc.Width = cfg.width;
        d.BufferDesc.Height = cfg.height;
        changed = true;
    }
    if (nativeDesktopMode11)
    {
        if (!d.Windowed)
            trace11("WARNING: native windowed descriptor was not set");
        d.Windowed = TRUE;
        log("D3D11 desktop mode: creating matching windowed swap chain");
        char msg[160];
        std::snprintf(msg, sizeof(msg), "CreateDeviceAndSwapChain begin nativeWindowed=%d %ux%u refresh=%u/%u flags=%x",
                      desc->Windowed, d.BufferDesc.Width, d.BufferDesc.Height, d.BufferDesc.RefreshRate.Numerator,
                      d.BufferDesc.RefreshRate.Denominator, d.Flags);
        trace11(msg);
    }
    if (cfg.window == Window::Exclusive)
    {
        d.Windowed = FALSE;
        d.BufferDesc.RefreshRate = {0, 0};
        changed = true;
    }
    auto mon = selectedMonitor(nearest(d.OutputWindow));
    if (!nativeDesktopMode11 && !d.Windowed &&
        validRefresh(mon, d.BufferDesc.Width, d.BufferDesc.Height, cfg.refresh))
    {
        d.BufferDesc.RefreshRate = {static_cast<UINT>(cfg.refresh), 1};
        changed = true;
    }
    HRESULT hr;
    if (nativeDesktopMode11)
    {
        hr = real11(adapter, type, software, flags, levels, count, sdk, &d, sc, device, feature, context);
        char msg[128];
        std::snprintf(msg, sizeof(msg), "D3D11 desktop swap-chain creation returned 0x%08lx", static_cast<unsigned long>(hr));
        log(msg);
        trace11(msg);
    }
    else if (changed)
    {
        IDXGISwapChain *createdSwapChain{};
        ID3D11Device *createdDevice{};
        ID3D11DeviceContext *createdContext{};
        D3D_FEATURE_LEVEL createdFeature{};
        hr = real11(adapter, type, software, flags, levels, count, sdk, &d, sc ? &createdSwapChain : nullptr,
                    device ? &createdDevice : nullptr, feature ? &createdFeature : nullptr,
                    context ? &createdContext : nullptr);
        if (SUCCEEDED(hr))
        {
            if (sc)
                *sc = createdSwapChain;
            if (device)
                *device = createdDevice;
            if (feature)
                *feature = createdFeature;
            if (context)
                *context = createdContext;
        }
        else
        {
            if (createdContext)
                createdContext->Release();
            if (createdSwapChain)
                createdSwapChain->Release();
            if (createdDevice)
                createdDevice->Release();
            log("D3D11 override failed; retrying original swap-chain parameters");
            hr = real11(adapter, type, software, flags, levels, count, sdk, desc, sc, device, feature, context);
        }
    }
    else
        hr = real11(adapter, type, software, flags, levels, count, sdk, desc, sc, device, feature, context);
    if (SUCCEEDED(hr) && sc && *sc)
    {
        DXGI_SWAP_CHAIN_DESC actual{};
        if (SUCCEEDED((*sc)->GetDesc(&actual)))
        {
            D3DPRESENT_PARAMETERS p{};
            p.Windowed = actual.Windowed;
            p.BackBufferWidth = actual.BufferDesc.Width;
            p.BackBufferHeight = actual.BufferDesc.Height;
            setGameWindow(actual.OutputWindow);
            logMode("D3D11 swap chain", p);
            if (nativeDesktopMode11)
            {
                char descMsg[128];
                std::snprintf(descMsg, sizeof(descMsg), "Actual swap chain: %ux%u windowed=%d flags=%x",
                              actual.BufferDesc.Width, actual.BufferDesc.Height, actual.Windowed, actual.Flags);
                trace11(descMsg);
                RECT client{};
                if (GetClientRect(actual.OutputWindow, &client))
                {
                    char msg[128];
                    std::snprintf(msg, sizeof(msg), "D3D11 desktop client: %ldx%ld",
                                  client.right - client.left, client.bottom - client.top);
                    log(msg);
                    trace11(msg);
                }
            }
        }
        recordRenderSize11(*sc);
        if (!nativeDesktopMode11)
            HOOK(*sc, 13, traceResizeBuffers11);
        if (nativeDesktopMode11)
        {
            HOOK(*sc, 9, traceGetBuffer11);
            HOOK(*sc, 10, traceFullscreen11);
            HOOK(*sc, 13, traceResizeBuffers11);
            HOOK(*sc, 14, traceResizeTarget11);
        }
        HOOK(*sc, 8, onPresent11);
        if (cfg.anisotropy && device && *device)
            HOOK(*device, 23, onSampler11);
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
    if (cfg.window == Window::Windowed || cfg.window == Window::Borderless)
    {
        nativeDesktopMode11 = installNativeDesktopMode11();
        if (nativeDesktopMode11)
        {
            log("D3D11 native desktop startup enabled");
            trace11("Native desktop guards passed; windowed descriptor installed");
            trace11(installMovieTrace11() ? "Native movie tracing installed" : "Native movie tracing guard mismatch");
        }
        else
        {
            cfg.window = Window::Native;
            cfg.width = cfg.height = 0;
            cfg.refresh = 0;
            log("D3D11 native desktop startup guard mismatch; using native display mode");
            trace11("Native desktop guards failed; original mode retained");
        }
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

struct DesktopResizeProfile
{
    U32 site, native, window, flag;
};

constexpr DesktopResizeProfile desktopResizeProfiles[] = {
    {0xbcd66, 0xb8d10, 0x4, 0x5c},
    {0xc8d8b, 0xc6720, 0x108, 0x13d},
    {0x7c737, 0x7c690, 0x10, 0x61}
};

using DesktopUpdate = void(__thiscall *)(void *);
DesktopUpdate nativeDesktopUpdate{};
int desktopEdition{};

struct DesktopTrial
{
    enum class State
    {
        Idle,
        Applying,
        Reverting,
        Failed
    };
    State state = State::Idle;
    HWND window{};
    LONG_PTR style{};
    RECT outer{};
    Window oldMode = Window::Native;
    U32 oldSize{}, target{}, frame{};
    ULONGLONG deadline{};
} desktopTrial;

bool desktopOwner(BYTE *owner, HWND &window)
{
    if (!owner || !renderWindowed.load() || !renderSize.load() || !gameWindow ||
        !presentedFrames.load())
        return false;
    const auto &p = desktopResizeProfiles[desktopEdition - 1];
    std::memcpy(&window, owner + p.window, sizeof(window));
    if (window != gameWindow || GetWindowThreadProcessId(window, nullptr) != GetCurrentThreadId() ||
        !IsWindowVisible(window) || IsIconic(window))
        return false;
    if (desktopEdition == 1)
        return owner[0x52] != 0;
    if (desktopEdition == 2)
    {
        U32 mode{};
        std::memcpy(&mode, owner + 0x114, sizeof(mode));
        return mode != 3;
    }
    return nativeDesktopMode11 && owner[0x30] == 0;
}

bool placeDesktop(HWND window, LONG_PTR style, const RECT &rect)
{
    SetLastError(0);
    if (!SetWindowLongPtrW(window, GWL_STYLE, style) && GetLastError())
        return false;
    return SetWindowPos(window, nullptr, rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top,
                        SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED) != FALSE;
}

bool desktopRect(HWND window, Window mode, U32 requested, LONG_PTR &style, RECT &rect, U32 &size)
{
    const auto monitor = nearest(window);
    const bool borderless = mode == Window::Borderless;
    const RECT available = monitorRect(monitor, !borderless);
    style = GetWindowLongPtrW(window, GWL_STYLE);
    style = borderless ? (style & ~static_cast<LONG_PTR>(WS_OVERLAPPEDWINDOW)) | WS_POPUP :
                        (style & ~static_cast<LONG_PTR>(WS_POPUP)) | WS_OVERLAPPEDWINDOW;
    RECT frame{};
    if (!borderless && !adjustClientRect(&frame, static_cast<DWORD>(style), GetMenu(window) != nullptr,
        static_cast<DWORD>(GetWindowLongPtrW(window, GWL_EXSTYLE)), monitor))
        return false;
    const LONG frameWidth = frame.right - frame.left, frameHeight = frame.bottom - frame.top;
    const LONG maxWidth = available.right - available.left - frameWidth;
    const LONG maxHeight = available.bottom - available.top - frameHeight;
    if (maxWidth < 640 || maxHeight < 480 || maxWidth > 16384 || maxHeight > 16384)
        return false;
    const auto dimensions = RuntimePolicy::DesktopSize(borderless, requested >> 16, requested & 0xffff,
                                                        maxWidth, maxHeight);
    if (dimensions.width < 640 || dimensions.height < 480)
        return false;
    const LONG width = static_cast<LONG>(dimensions.width) + frameWidth;
    const LONG height = static_cast<LONG>(dimensions.height) + frameHeight;
    rect.left = available.left + (available.right - available.left - width) / 2;
    rect.top = available.top + (available.bottom - available.top - height) / 2;
    rect.right = rect.left + width;
    rect.bottom = rect.top + height;
    size = (dimensions.width << 16) | dimensions.height;
    return true;
}

void rollbackDesktop(BYTE *owner)
{
    auto &t = desktopTrial;
    desktopSizeOverride = t.oldSize;
    desktopModeOverride = static_cast<int>(t.oldMode);
    t.target = t.oldSize;
    t.frame = presentedFrames.load();
    t.deadline = GetTickCount64() + 12000;
    if (!placeDesktop(t.window, t.style, t.outer))
    {
        t.state = DesktopTrial::State::Failed;
        log("Desktop rollback window placement failed; restart recovery retained");
        return;
    }
    owner[desktopResizeProfiles[desktopEdition - 1].flag] = 1;
    t.state = DesktopTrial::State::Reverting;
    log("Native desktop rollback requested");
}

void updateDesktop(BYTE *owner)
{
    auto &t = desktopTrial;
    if (t.state == DesktopTrial::State::Failed ||
        (t.state == DesktopTrial::State::Idle && !DisplayRecovery::HasLiveRequest()))
        return;
    HWND window{};
    if (!desktopOwner(owner, window))
        return;
    if (t.state != DesktopTrial::State::Idle)
    {
        if (t.window != window)
            return;
        RECT client{};
        const bool matched = GetClientRect(window, &client) && renderSize.load() == t.target &&
            client.right - client.left == static_cast<LONG>(t.target >> 16) &&
            client.bottom - client.top == static_cast<LONG>(t.target & 0xffff) && presentedFrames.load() != t.frame;
        if (t.state == DesktopTrial::State::Reverting)
        {
            if (matched)
            {
                const bool saved = DisplayRecovery::FinishLiveRollback();
                t.state = saved ? DesktopTrial::State::Idle : DesktopTrial::State::Failed;
                log(saved ? "Native desktop rollback completed" : "Desktop configuration recovery failed; restart required");
            }
            else if (GetTickCount64() >= t.deadline)
            {
                t.state = DesktopTrial::State::Failed;
                log("Native desktop rollback timed out; restart recovery retained");
            }
            return;
        }
        if (matched)
            DisplayRecovery::ReadyLive();
        const auto result = DisplayRecovery::PollLive();
        if (result == DisplayRecovery::LiveResult::Confirmed)
        {
            t.state = DesktopTrial::State::Idle;
            log("Native desktop settings confirmed");
        }
        else if (result == DisplayRecovery::LiveResult::Revert)
            rollbackDesktop(owner);
        return;
    }
    if (!DisplayRecovery::TakeLiveRequest())
        return;
    const auto oldMode = effectiveWindow();
    wchar_t mode[32]{};
    GetPrivateProfileStringW(L"Graphics", L"WindowMode", L"Native", mode, 32, ini.c_str());
    const auto requested = !_wcsicmp(mode, L"Windowed") ? Window::Windowed :
                           !_wcsicmp(mode, L"Borderless") ? Window::Borderless : Window::Native;
    if (!readInt(L"LiveDisplayChanges", 0) || (oldMode != Window::Windowed && oldMode != Window::Borderless) ||
        requested == Window::Native)
    {
        log("Display change requires restart; pending recovery journal retained");
        return;
    }
    U32 size = renderSize.load();
    const int w = readInt(L"Width", 0), h = readInt(L"Height", 0);
    if (w >= 640 && w <= 16384 && h >= 480 && h <= 16384)
        size = (static_cast<U32>(w) << 16) | static_cast<U32>(h);
    LONG_PTR style{};
    RECT rect{};
    if (!GetWindowRect(window, &t.outer) || !desktopRect(window, requested, size, style, rect, t.target) ||
        !DisplayRecovery::ActivateLive())
    {
        log("Native desktop trial unavailable; restart required");
        return;
    }
    t.window = window;
    t.style = GetWindowLongPtrW(window, GWL_STYLE);
    t.oldMode = oldMode;
    t.oldSize = renderSize.load();
    t.frame = presentedFrames.load();
    desktopModeOverride = static_cast<int>(requested);
    desktopSizeOverride = t.target;
    t.state = DesktopTrial::State::Applying;
    if (!placeDesktop(window, style, rect))
    {
        rollbackDesktop(owner);
        return;
    }
    owner[desktopResizeProfiles[desktopEdition - 1].flag] = 1;
    log("Native desktop resize queued; waiting for matching presentation");
}

void __fastcall pollDesktop(void *self, void *)
{
    if (desktopEdition == 3)
        nativeDesktopUpdate(self);
    static thread_local bool updating = false;
    if (!updating)
    {
        struct UpdateScope
        {
            bool &flag;
            explicit UpdateScope(bool &value) : flag(value)
            {
                flag = true;
            }

            ~UpdateScope()
            {
                flag = false;
            }
        } scope(updating);
        updateDesktop(static_cast<BYTE *>(self));
    }
    if (desktopEdition != 3)
        nativeDesktopUpdate(self);
}

bool installDesktopResize(int edition)
{
    const auto &p = desktopResizeProfiles[edition - 1];
    constexpr BYTE previous[][3] = {{0x8b, 0x4f, 0x0c}, {0x8b, 0x4f, 0x04}, {0xd0, 0x8b, 0xce}};
    constexpr BYTE tail9[] = {0x8b, 0x4c, 0x24, 0x18, 0x5f};
    constexpr BYTE tail11[] = {0x80, 0x7e, 0x61, 0x00, 0x74, 0x0d, 0x6a, 0x01, 0x8b, 0xce};
    constexpr BYTE poll1[] = {0x56, 0x8b, 0xf1, 0x80, 0x7e, 0x5c, 0x00, 0x74, 0x0b};
    constexpr BYTE poll2[] = {0x56, 0x8b, 0xf1, 0x80, 0xbe, 0x3d, 0x01, 0x00, 0x00, 0x00, 0x74, 0x0e};
    constexpr BYTE poll3[] = {0x56, 0x8b, 0xf1, 0x8b, 0x46, 0x10, 0x50, 0xff, 0x15};
    const BYTE *entry = edition == 1 ? poll1 : edition == 2 ? poll2 : poll3;
    const size_t length = edition == 1 ? sizeof(poll1) : edition == 2 ? sizeof(poll2) : sizeof(poll3);
    if (!matchesCall(p.site, p.native) || std::memcmp(base + p.site - 3, previous[edition - 1], 3) ||
        std::memcmp(base + p.native, entry, length) ||
        std::memcmp(base + p.site + 5, edition == 3 ? tail11 : tail9, edition == 3 ? sizeof(tail11) : sizeof(tail9)))
    {
        log("Native desktop resize guard mismatch; restart required");
        return false;
    }
    desktopEdition = edition;
    nativeDesktopUpdate = reinterpret_cast<DesktopUpdate>(base + p.native);
    if (!write32(p.site + 1, reinterpret_cast<U32>(pollDesktop) - reinterpret_cast<U32>(base + p.site + 5)))
        return false;
    log("Native desktop resize dispatch installed");
    return true;
}
}

extern "C" __declspec(dllexport) void __cdecl InfinityFixInitialize()
{
    try
    {
        base = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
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
        readConfig(safe);
        resetLog();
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
        if (safe)
        {
            cfg = Settings{};
            cfg.expand = false;
            log("Safe startup: graphics overrides disabled for this launch");
        }
        initializeLive(safe);
        DisplayRecovery::SetLogger(log);
        log(game3   ? "Game profile: Disney Infinity 3.0"
            : game2 ? "Game profile: Disney Infinity 2.0"
                    : "Game profile: Disney Infinity 1.0");
        if (cfg.dpi)
        {
            auto user = GetModuleHandleW(L"user32.dll");
            using Context = BOOL(WINAPI *)(HANDLE);
            using DPI = BOOL(WINAPI *)();
            auto context = reinterpret_cast<Context>(GetProcAddress(user, "SetProcessDpiAwarenessContext"));
            auto system = reinterpret_cast<DPI>(GetProcAddress(user, "SetProcessDPIAware"));
            if (cfg.dpi == 2 && context && context(reinterpret_cast<HANDLE>(static_cast<INT_PTR>(-4))))
                log("Per-monitor V2 DPI awareness enabled");
            else if (system && system())
                log("System DPI awareness enabled");
            else
                log("DPI awareness unchanged (already set or unsupported)");
        }
        if (game3)
            initializeTrace11(cfg.window == Window::Windowed || cfg.window == Window::Borderless);
        QualityOfLife::Initialize(ini, edition, log);
        if (!safe)
            installCameraProjection(edition);
        if (!safe)
            installHudViewport(edition);
        if (!safe)
            installMovieFraming(edition);
        skipStartupLogos(edition);
        extendModes(edition);
        if (game3)
            installGraphics3();
        else
            installGraphics(edition);
        if (!safe && (cfg.window == Window::Windowed || cfg.window == Window::Borderless) && (!game3 || nativeDesktopMode11))
            installDesktopResize(edition);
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
