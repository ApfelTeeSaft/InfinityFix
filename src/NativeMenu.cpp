#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "NativeMenu.h"
#include "QualityOfLife.h"
#include "RuntimePolicy.h"
#include "DisplayRecovery.h"
#include <cstdint>
#include <atomic>
#include <cstring>
#include <cwchar>
#include <iterator>

namespace NativeMenu
{
namespace
{
constexpr int magic = -73100;
using Callback = int(__thiscall *)(void *, void *);
using ReadInt = int(__cdecl *)(void *, int);
using PushNumber = void(__cdecl *)(void *, double);
using PushBool = void(__cdecl *)(void *, int);
BYTE *base{};
std::wstring ini;
Logger log{};
std::atomic<bool> handshakeLogged{false};
int gameEdition = 1;
Callback originalGet{}, originalApply{}, originalCount{};
using PushInt = void(__cdecl *)(void *, int);
PushInt pushInt{};
using GetTop = int(__cdecl *)(void *);
GetTop getTop{};
ReadInt integer{};
PushNumber number{};
PushBool boolean{};
const wchar_t *const windows[] = {L"Native", L"Windowed", L"Borderless", L"Exclusive"};
const wchar_t *const backends[] = {L"Auto", L"Native", L"SDL"};

int findValue(const wchar_t *section, const wchar_t *key, const wchar_t *const *values, int count)
{
    wchar_t v[64]{};
    GetPrivateProfileStringW(section, key, values[0], v, static_cast<DWORD>(std::size(v)), ini.c_str());
    for (int i = 0; i < count; ++i)
        if (!_wcsicmp(v, values[i]))
            return i;
    return 0;
}

int current(int cat)
{
    switch (cat)
    {
    case 1:
    {
        int v = static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"FPSLimit", 0, ini.c_str()));
        return v == 30 || v == 60 || v == 120 || v == 144 || v == 165 || v == 240 ? v : 0;
    }
    case 2:
        return findValue(L"Graphics", L"WindowMode", windows, static_cast<int>(std::size(windows)));
    case 3:
    {
        int v = static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"VSync", -1, ini.c_str()));
        return v == 0 || v == 1 ? v : -1;
    }
    case 5:
        return findValue(L"Controllers", L"Backend", backends, static_cast<int>(std::size(backends)));
    case 6:
    {
        int v = static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"BackgroundFPS", 0, ini.c_str()));
        return v == 15 || v == 30 || v == 60 ? v : 0;
    }
    case 8:
    case 12:
        return 0;
    case 9:
        return GetPrivateProfileIntW(L"Graphics", L"SkipStartupLogos", 0, ini.c_str()) != 0;
    case 10:
    {
        int v = static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"Anisotropy", 0, ini.c_str()));
        return v == 2 || v == 4 || v == 8 || v == 16 ? v : 0;
    }
    case 13:
        return RuntimePolicy::ValidFovOffset(static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"FOVOffset", 0, ini.c_str())));
    case 14:
        return GetPrivateProfileIntW(L"Graphics", L"AspectFOV", 0, ini.c_str()) == 1;
    case 15:
        return RuntimePolicy::ValidHudScale(static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"HUDScale", 100, ini.c_str())));
    case 16:
        return RuntimePolicy::ValidHudInset(static_cast<int>(GetPrivateProfileIntW(L"Graphics", L"HUDSafeZone", 0, ini.c_str())));
    case 17:
        return GetPrivateProfileIntW(L"Graphics", L"HUDCenter", 0, ini.c_str()) == 1;
    case 18:
        return GetPrivateProfileIntW(L"Graphics", L"MovieFraming", 0, ini.c_str()) == 1;
    case 19:
        return GetPrivateProfileIntW(L"Graphics", L"LiveDisplayChanges", 0, ini.c_str()) == 1;
    case 11:
        return GetPrivateProfileIntW(L"Graphics", L"MuteUnfocused", 0, ini.c_str()) != 0;
    case 7:
        return GetPrivateProfileIntW(L"Graphics", L"FPSCounter", 0, ini.c_str()) != 0;
    default:
        return 1;
    }
}

bool save(int cat, int val)
{
    const wchar_t *section = L"Graphics";
    const wchar_t *key = nullptr;
    const wchar_t *value = nullptr;
    wchar_t text[32]{};
    switch (cat)
    {
    case 1:
        if (val != 0 && val != 30 && val != 60 && val != 120 && val != 144 && val != 165 && val != 240)
            return false;
        key = L"FPSLimit";
        break;
    case 2:
        if (val < 0 || val >= static_cast<int>(std::size(windows)))
            return false;
        if (val == current(cat))
            return true;
        if (!DisplayRecovery::Stage())
            return false;
        key = L"WindowMode";
        value = windows[val];
        break;
    case 3:
        if (val < -1 || val > 1)
            return false;
        key = L"VSync";
        break;
    case 5:
        if (val < 0 || val >= static_cast<int>(std::size(backends)))
            return false;
        section = L"Controllers";
        key = L"Backend";
        value = backends[val];
        break;
    case 6:
        if (val != 0 && val != 15 && val != 30 && val != 60)
            return false;
        key = L"BackgroundFPS";
        break;
    case 9:
        if (val != 0 && val != 1)
            return false;
        key = L"SkipStartupLogos";
        break;
    case 10:
        if (val != 0 && val != 2 && val != 4 && val != 8 && val != 16)
            return false;
        key = L"Anisotropy";
        break;
    case 13:
        if (RuntimePolicy::ValidFovOffset(val) != val)
            return false;
        key = L"FOVOffset";
        break;
    case 14:
        if (val != 0 && val != 1)
            return false;
        key = L"AspectFOV";
        break;
    case 15:
        if (RuntimePolicy::ValidHudScale(val) != val)
            return false;
        key = L"HUDScale";
        break;
    case 16:
        if (RuntimePolicy::ValidHudInset(val) != val)
            return false;
        key = L"HUDSafeZone";
        break;
    case 17:
        if (val != 0 && val != 1)
            return false;
        key = L"HUDCenter";
        break;
    case 18:
    case 19:
        if (val != 0 && val != 1)
            return false;
        key = cat == 18 ? L"MovieFraming" : L"LiveDisplayChanges";
        break;
    case 11:
        if (val != 0 && val != 1)
            return false;
        key = L"MuteUnfocused";
        break;
    case 8:
        if (val == 1)
            QualityOfLife::OpenExporter();
        return val == 0 || val == 1;
    case 12:
        if (val == 1)
            QualityOfLife::OpenImporter();
        return val == 0 || val == 1;
    case 7:
        if (val != 0 && val != 1)
            return false;
        key = L"FPSCounter";
        break;
    default:
        return false;
    }
    if (!value)
    {
        _snwprintf_s(text, std::size(text), _TRUNCATE, L"%d", val);
        value = text;
    }
    const bool saved = WritePrivateProfileStringW(section, key, value, ini.c_str()) != FALSE;
    if (saved && cat == 2 && current(19))
        DisplayRecovery::QueueLive();
    return saved;
}

int desktopResolution(int width, int height)
{
    if (!current(19) || (current(2) != 1 && current(2) != 2) || width < 640 || height < 480 ||
        width > 16384 || height > 16384)
        return 0;
    if (!DisplayRecovery::Stage())
    {
        log("Resolution change refused: display trial already active");
        return -1;
    }
    wchar_t w[16]{}, h[16]{};
    _snwprintf_s(w, std::size(w), _TRUNCATE, L"%d", width);
    _snwprintf_s(h, std::size(h), _TRUNCATE, L"%d", height);
    if (WritePrivateProfileStringW(L"Graphics", L"Width", w, ini.c_str()) &&
        WritePrivateProfileStringW(L"Graphics", L"Height", h, ini.c_str()))
    {
        DisplayRecovery::QueueLive();
        log("Native menu: desktop resolution trial queued");
        return 1;
    }
    log("Native menu: desktop resolution save failed; recovery journal retained");
    return -1;
}

const char *savedMessage(int cat, bool ok)
{
    if (!ok)
        return "Native menu: failed to save setting";
    if (cat == 2)
        return "Native menu: display setting saved (desktop trial or restart)";
    if (cat == 13 || cat == 14)
        return "Native menu: camera setting saved (next camera update)";
    if (cat == 18)
        return "Native menu: movie framing saved (next movie submission)";
    if (cat == 19)
        return "Native menu: live desktop trial preference saved";
    if (cat == 1 || cat == 6 || cat == 7 || cat == 11 || (cat == 3 && gameEdition == 3))
        return "Native menu: setting saved (live)";
    return "Native menu: setting saved (restart required)";
}

int __fastcall get(void *self, void *, void *L)
{
    int i = integer(L, 1);
    if (i <= magic && i >= magic - 19)
    {
        if (i == magic && !handshakeLogged.exchange(true))
            log("Native menu script handshake confirmed");
        number(L, static_cast<double>(current(magic - i)));
        number(L, static_cast<double>(magic));
        return 2;
    }
    return originalGet(self, L);
}

int __fastcall apply(void *self, void *, void *L)
{
    int w = integer(L, 1);
    if (w < magic && w >= magic - 19)
    {
        int val = integer(L, 2);
        bool ok = save(magic - w, val);
        if (magic - w != 8 && magic - w != 12)
            log(savedMessage(magic - w, ok));
        boolean(L, ok ? 1 : 0);
        return 1;
    }
    if (w >= 640)
    {
        const int result = desktopResolution(w, integer(L, 2));
        if (result)
        {
            boolean(L, result > 0 ? 1 : 0);
            return 1;
        }
    }
    return originalApply(self, L);
}

int __fastcall get2(void *self, void *, void *L)
{
    int i = integer(L, 1);
    if (i < magic && i >= magic - 19)
    {
        pushInt(L, current(magic - i));
        return 1;
    }
    return originalGet(self, L);
}

int __fastcall apply2(void *self, void *, void *L)
{
    int w = integer(L, 1);
    if (w < magic && w >= magic - 19)
    {
        bool ok = save(magic - w, integer(L, 2));
        if (magic - w != 8 && magic - w != 12)
            log(savedMessage(magic - w, ok));
        return 0;
    }
    if (w >= 640 && desktopResolution(w, integer(L, 2)))
        return 0;
    return originalApply(self, L);
}

int __fastcall count2(void *self, void *, void *L)
{
    const bool request = getTop(L) == 1;
    int n = originalCount(self, L);
    if (!request || n != 1)
        return n;
    pushInt(L, magic);
    if (!handshakeLogged.exchange(true))
        log("Sequel native menu handshake available");
    return 2;
}

bool write(DWORD rva, std::uintptr_t v)
{
    auto dst = base + rva;
    DWORD old{}, tmp{};
    if (!VirtualProtect(dst, sizeof(v), PAGE_EXECUTE_READWRITE, &old))
        return false;
    std::memcpy(dst, &v, sizeof(v));
    FlushInstructionCache(GetCurrentProcess(), dst, sizeof(v));
    VirtualProtect(dst, sizeof(v), old, &tmp);
    return true;
}

bool operand(DWORD rva, DWORD fn)
{
    std::uintptr_t value{};
    std::memcpy(&value, base + rva, 4);
    return base[rva - 1] == 0xb8 && base[rva + 4] == 0x50 &&
           value == reinterpret_cast<std::uintptr_t>(base + fn);
}
}

bool Initialize(BYTE *image, const std::wstring &settings, Logger logger, int edition)
{
    gameEdition = edition;
    base = image;
    ini = settings;
    log = logger;
    if (!GetPrivateProfileIntW(L"NativeMenu", L"Enabled", 1, ini.c_str()))
    {
        log("Native menu bridge disabled");
        return false;
    }
    if (edition == 2 || edition == 3)
    {
        const DWORD r[] = {edition == 3 ? 0x789286u : 0x768e48u, edition == 3 ? 0x789254u : 0x768e16u,
                           edition == 3 ? 0x78923bu : 0x768dfdu},
                    f[] = {edition == 3 ? 0x73f790u : 0x72e540u, edition == 3 ? 0x73f6f0u : 0x72e4a0u,
                           edition == 3 ? 0x73f6c0u : 0x72e470u};
        const DWORD read = edition == 3 ? 0xf0f190u : 0x6b4a0u, push = edition == 3 ? 0xf0d7e0u : 0x69b20u,
                    top = edition == 3 ? 0xf0d0e0u : 0x69420u;
        const BYTE readSig[] = {0x53, 0x8b, 0x5c, 0x24, 0x0c, 0x56},
                   pushSig[] = {0x8b, 0x4c, 0x24, 0x04, 0x8b, 0x41, 0x08, 0x66, 0x0f, 0x6e},
                   topSig[] = {0x8b, 0x4c, 0x24, 0x04, 0x8b, 0x41, 0x08, 0x2b, 0x41, 0x0c};
        if (!operand(r[0], f[0]) || !operand(r[1], f[1]) || !operand(r[2], f[2]) ||
            std::memcmp(base + read, readSig, sizeof(readSig)) ||
            std::memcmp(base + push, pushSig, sizeof(pushSig)) ||
            std::memcmp(base + top, topSig, sizeof(topSig)))
        {
            log("Sequel native menu guard mismatch");
            return false;
        }
        originalApply = reinterpret_cast<Callback>(base + f[0]);
        originalGet = reinterpret_cast<Callback>(base + f[1]);
        originalCount = reinterpret_cast<Callback>(base + f[2]);
        integer = reinterpret_cast<ReadInt>(base + read);
        pushInt = reinterpret_cast<PushInt>(base + push);
        getTop = reinterpret_cast<GetTop>(base + top);
        const std::uintptr_t replacements[] = {reinterpret_cast<std::uintptr_t>(apply2),
                                               reinterpret_cast<std::uintptr_t>(get2),
                                               reinterpret_cast<std::uintptr_t>(count2)};
        size_t i = 0;
        for (; i < 3; ++i)
            if (!write(r[i], replacements[i]))
                break;
        if (i != 3)
        {
            while (i)
            {
                --i;
                write(r[i], reinterpret_cast<std::uintptr_t>(base + f[i]));
            }
            log("Sequel native menu bridge rolled back");
            return false;
        }
        log("Sequel native menu bridge installed");
        return true;
    }

    constexpr DWORD getRva = 0x84a23c, applyRva = 0x84a255, getFn = 0x8312d0, applyFn = 0x831380;
    const BYTE checkInt[] = {0x53, 0x8b, 0x5c, 0x24, 0x0c, 0x56};
    const BYTE pushNum[] = {0x8b, 0x4c, 0x24, 0x04, 0x8b, 0x41, 0x08};
    const BYTE pushBoolean[] = {0x8b, 0x44, 0x24, 0x04, 0x8b, 0x48, 0x08};
    if (!operand(getRva, getFn) || !operand(applyRva, applyFn) ||
        std::memcmp(base + 0x65fc0, checkInt, sizeof(checkInt)) ||
        std::memcmp(base + 0x64580, pushNum, sizeof(pushNum)) ||
        std::memcmp(base + 0x64720, pushBoolean, sizeof(pushBoolean)))
    {
        log("Native menu bridge skipped: binary guard mismatch");
        return false;
    }
    originalGet = reinterpret_cast<Callback>(base + getFn);
    originalApply = reinterpret_cast<Callback>(base + applyFn);
    integer = reinterpret_cast<ReadInt>(base + 0x65fc0);
    number = reinterpret_cast<PushNumber>(base + 0x64580);
    boolean = reinterpret_cast<PushBool>(base + 0x64720);

    if (!write(applyRva, reinterpret_cast<std::uintptr_t>(apply)))
        return false;
    if (!write(getRva, reinterpret_cast<std::uintptr_t>(get)))
    {
        write(applyRva, reinterpret_cast<std::uintptr_t>(originalApply));
        log("Native menu bridge failed: reverted registration");
        return false;
    }
    log("Native menu bridge installed (original resolution callbacks preserved)");
    return true;
}
}
