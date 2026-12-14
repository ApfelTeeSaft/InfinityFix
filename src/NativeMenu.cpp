#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "NativeMenu.h"
#include "QualityOfLife.h"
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
    return WritePrivateProfileStringW(section, key, value, ini.c_str()) != FALSE;
}

int __fastcall get(void *self, void *, void *L)
{
    int i = integer(L, 1);
    if (i <= magic && i >= magic - 12)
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
    if (w < magic && w >= magic - 12)
    {
        int val = integer(L, 2);
        bool ok = save(magic - w, val);
        if (magic - w != 8 && magic - w != 12)
            log(ok ? "Native menu: setting saved (restart required)" : "Native menu: failed to save setting");
        boolean(L, ok ? 1 : 0);
        return 1;
    }
    return originalApply(self, L);
}

int __fastcall get2(void *self, void *, void *L)
{
    int i = integer(L, 1);
    if (i < magic && i >= magic - 12)
    {
        pushInt(L, current(magic - i));
        return 1;
    }
    return originalGet(self, L);
}

int __fastcall apply2(void *self, void *, void *L)
{
    int w = integer(L, 1);
    if (w < magic && w >= magic - 12)
    {
        bool ok = save(magic - w, integer(L, 2));
        if (magic - w != 8 && magic - w != 12)
            log(ok ? "Native menu: setting saved (restart required)" : "Native menu: failed to save setting");
        return 0;
    }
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
