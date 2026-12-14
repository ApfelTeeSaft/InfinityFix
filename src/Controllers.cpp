#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "Controllers.h"
#include <Xinput.h>
#include <array>
#include <algorithm>
#include <cstring>
#include <cwchar>
#include <mutex>
#include <filesystem>
#include <fstream>
#include <string>

namespace ControllerFix
{
namespace
{
using StateFn = DWORD(WINAPI *)(DWORD, XINPUT_STATE *);
using CapsFn = DWORD(WINAPI *)(DWORD, DWORD, XINPUT_CAPABILITIES *);
using RumbleFn = DWORD(WINAPI *)(DWORD, XINPUT_VIBRATION *);
using FileW = HANDLE(WINAPI *)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
using FileA = HANDLE(WINAPI *)(LPCSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
StateFn nativeState{};
CapsFn nativeCaps{};
RumbleFn nativeRumble{};
FileW realW{};
FileA realA{};
Logger log{};
std::mutex lock;
bool useSDL = false, detectionSDL = false;
HMODULE sdl{};
struct Pad;

struct SDLApi
{
    int(__cdecl *init)(unsigned){};
    int(__cdecl *num)(){};
    int(__cdecl *is)(int){};
    Pad *(__cdecl *open)(int){};
    void(__cdecl *close)(Pad *){};
    int(__cdecl *attached)(Pad *){};
    int(__cdecl *type)(Pad *){};
    unsigned short(__cdecl *product)(Pad *){};
    void(__cdecl *update)(){};
    short(__cdecl *axis)(Pad *, int){};
    unsigned char(__cdecl *button)(Pad *, int){};
    int(__cdecl *rumble)(Pad *, unsigned short, unsigned short, unsigned){};
    int(__cdecl *indexid)(int){};
    void *(__cdecl *joystick)(Pad *){};
    int(__cdecl *instance)(void *){};
    int(__cdecl *eventstate)(int){};
    int(__cdecl *joystickeventstate)(int){};
} api;

struct Slot
{
    Pad *p{};
    int id = -1;
    const char *family = "unknown";
    XINPUT_GAMEPAD old{};
    DWORD packet = 0;
    WORD low = 0, high = 0;
    ULONGLONG renewed = 0;
};

std::array<Slot, 4> slots{};
ULONGLONG scanned = 0;
std::wstring root, archive, redirect;

const char *classify(Pad *p)
{
    switch (api.type(p))
    {
    case 1:
        return "xbox360";
    case 2:
    {
        auto id = api.product(p);
        return id == 0x0b12 || id == 0x0b13 || id == 0x0b22 ? "xboxseries" : "xboxone";
    }
    case 3:
        return "ps3";
    case 4:
        return "ps4";
    case 7:
        return "ps5";
    default:
        return "unknown";
    }
}

void scan(bool force = false)
{
    if (!detectionSDL)
        return;
    auto now = GetTickCount64();
    if (!force && scanned && now - scanned < 500)
        return;
    scanned = now;
    for (auto &s : slots)
        if (s.p && !api.attached(s.p))
        {
            api.close(s.p);
            s = Slot{};
            log("Controller disconnected");
        }
    for (int i = 0, n = api.num(); i < n; ++i)
    {
        if (!api.is(i))
            continue;
        int id = api.indexid(i);
        if (id < 0)
            continue;
        bool found = false;
        for (auto &s : slots)
            if (s.p && s.id == id)
                found = true;
        if (found)
            continue;
        auto it = std::find_if(slots.begin(), slots.end(), [](const Slot &s) { return !s.p; });
        if (it == slots.end())
            break;
        Pad *p = api.open(i);
        if (!p)
            continue;
        it->p = p;
        it->id = api.instance(api.joystick(p));
        it->family = classify(p);
        log(it->family);
    }
}

SHORT invert(short v)
{
    return v == -32768 ? 32767 : static_cast<SHORT>(-v);
}

BYTE trigger(short v)
{
    return static_cast<BYTE>(std::clamp<int>(v, 0, 32767) * 255 / 32767);
}

DWORD WINAPI state(DWORD i, XINPUT_STATE *out)
{
    if (!out)
        return ERROR_BAD_ARGUMENTS;
    if (i >= 4)
        return ERROR_DEVICE_NOT_CONNECTED;
    if (!useSDL)
        return nativeState(i, out);
    std::lock_guard<std::mutex> g(lock);
    api.update();
    scan();
    auto &s = slots[i];
    if (!s.p)
        return ERROR_DEVICE_NOT_CONNECTED;
    XINPUT_GAMEPAD p{};
    constexpr WORD buttons[] = {XINPUT_GAMEPAD_A,
                                XINPUT_GAMEPAD_B,
                                XINPUT_GAMEPAD_X,
                                XINPUT_GAMEPAD_Y,
                                XINPUT_GAMEPAD_BACK,
                                0,
                                XINPUT_GAMEPAD_START,
                                XINPUT_GAMEPAD_LEFT_THUMB,
                                XINPUT_GAMEPAD_RIGHT_THUMB,
                                XINPUT_GAMEPAD_LEFT_SHOULDER,
                                XINPUT_GAMEPAD_RIGHT_SHOULDER,
                                XINPUT_GAMEPAD_DPAD_UP,
                                XINPUT_GAMEPAD_DPAD_DOWN,
                                XINPUT_GAMEPAD_DPAD_LEFT,
                                XINPUT_GAMEPAD_DPAD_RIGHT};
    for (int b = 0; b < 15; ++b)
        if (api.button(s.p, b))
            p.wButtons |= buttons[b];
    p.sThumbLX = api.axis(s.p, 0);
    p.sThumbLY = invert(api.axis(s.p, 1));
    p.sThumbRX = api.axis(s.p, 2);
    p.sThumbRY = invert(api.axis(s.p, 3));
    p.bLeftTrigger = trigger(api.axis(s.p, 4));
    p.bRightTrigger = trigger(api.axis(s.p, 5));
    if (std::memcmp(&p, &s.old, sizeof(p)))
    {
        ++s.packet;
        s.old = p;
    }
    out->dwPacketNumber = s.packet;
    out->Gamepad = p;
    auto now = GetTickCount64();
    if (api.rumble && (s.low || s.high) && now - s.renewed >= 750)
    {
        api.rumble(s.p, s.low, s.high, 1500);
        s.renewed = now;
    }
    return ERROR_SUCCESS;
}

DWORD WINAPI caps(DWORD i, DWORD flags, XINPUT_CAPABILITIES *out)
{
    if (!out)
        return ERROR_BAD_ARGUMENTS;
    if (i >= 4)
        return ERROR_DEVICE_NOT_CONNECTED;
    if (!useSDL)
        return nativeCaps(i, flags, out);
    std::lock_guard<std::mutex> g(lock);
    api.update();
    scan();
    if (!slots[i].p)
        return ERROR_DEVICE_NOT_CONNECTED;
    *out = {};
    out->Type = XINPUT_DEVTYPE_GAMEPAD;
    out->SubType = XINPUT_DEVSUBTYPE_GAMEPAD;
    out->Gamepad.wButtons = 0xf3ff;
    out->Gamepad.bLeftTrigger = out->Gamepad.bRightTrigger = 255;
    out->Gamepad.sThumbLX = out->Gamepad.sThumbLY = out->Gamepad.sThumbRX = out->Gamepad.sThumbRY = 32767;
    out->Vibration.wLeftMotorSpeed = out->Vibration.wRightMotorSpeed = api.rumble ? 65535 : 0;
    return ERROR_SUCCESS;
}

DWORD WINAPI rumble(DWORD i, XINPUT_VIBRATION *v)
{
    if (!v)
        return ERROR_BAD_ARGUMENTS;
    if (i >= 4)
        return ERROR_DEVICE_NOT_CONNECTED;
    if (!useSDL)
        return nativeRumble(i, v);
    std::lock_guard<std::mutex> g(lock);
    scan();
    auto &s = slots[i];
    if (!s.p)
        return ERROR_DEVICE_NOT_CONNECTED;
    if (!api.rumble)
        return ERROR_NOT_SUPPORTED;
    s.low = v->wLeftMotorSpeed;
    s.high = v->wRightMotorSpeed;
    s.renewed = GetTickCount64();
    return api.rumble(s.p, s.low, s.high, (s.low || s.high) ? 1500 : 0) == 0 ? ERROR_SUCCESS
                                                                             : ERROR_NOT_SUPPORTED;
}

template <class T> bool set(BYTE *base, DWORD rva, T replacement, T &original)
{
    auto slot = reinterpret_cast<T *>(base + rva);
    DWORD old = 0, tmp = 0;
    if (!VirtualProtect(slot, sizeof(T), PAGE_READWRITE, &old))
        return false;
    original = *slot;
    *slot = replacement;
    VirtualProtect(slot, sizeof(T), old, &tmp);
    return true;
}

template <class T> void restore(BYTE *base, DWORD rva, T original)
{
    T unused{};
    set(base, rva, original, unused);
}

std::wstring full(const wchar_t *name)
{
    if (!name)
        return {};
    wchar_t b[32768];
    auto n = GetFullPathNameW(name, 32768, b, nullptr);
    return n && n < 32768 ? std::wstring(b, n) : std::wstring();
}

const wchar_t *replacement(const wchar_t *path, DWORD access, DWORD creation)
{
    if (!path || creation != OPEN_EXISTING ||
        (access & (GENERIC_WRITE | DELETE | FILE_WRITE_DATA | FILE_APPEND_DATA)))
        return nullptr;
    auto f = full(path);
    if (_wcsicmp(f.c_str(), archive.c_str()))
    {

        std::wstring raw(path);
        std::replace(raw.begin(), raw.end(), L'/', L'\\');
        constexpr wchar_t suffix[] = L"assets\\ui\\ui.zip";
        if (_wcsicmp(raw.c_str(), suffix) && _wcsicmp(raw.c_str(), L".\\assets\\ui\\ui.zip") &&
            _wcsicmp(raw.c_str(), L"ui\\ui.zip") && _wcsicmp(raw.c_str(), L".\\ui\\ui.zip"))
            return nullptr;
    }

    return redirect.empty() ? nullptr : redirect.c_str();
}

std::wstring desiredProfile()
{
    std::wstring family = L"xboxseries";
    if (detectionSDL)
    {
        for (auto &s : slots)
            if (s.p)
            {
                std::string a(s.family);
                if (a == "ps3" || a == "ps4" || a == "ps5")
                {
                    family.assign(a.begin(), a.end());
                    break;
                }
            }
    }
    return family;
}

std::wstring variant(const std::wstring &family)
{
    return root + L"\\InfinityFixControllerAssets\\" + family + L".zip";
}

bool identical(const std::wstring &a, const std::wstring &b)
{
    std::error_code e;
    auto as = std::filesystem::file_size(std::filesystem::path(a), e);
    if (e)
        return false;
    auto bs = std::filesystem::file_size(std::filesystem::path(b), e);
    if (e || as != bs)
        return false;
    std::ifstream x(std::filesystem::path(a), std::ios::binary),
        y(std::filesystem::path(b), std::ios::binary);
    if (!x || !y)
        return false;
    std::array<char, 16384> xb{}, yb{};
    while (x)
    {
        x.read(xb.data(), xb.size());
        y.read(yb.data(), yb.size());
        if (x.gcount() != y.gcount() || std::memcmp(xb.data(), yb.data(), static_cast<size_t>(x.gcount())))
            return false;
    }
    return x.eof() && y.eof();
}

bool activateProfile()
{
    auto family = desiredProfile();
    std::string familyName(family.begin(), family.end());
    log(("Selected prompt profile: " + familyName).c_str());
    auto target = variant(family);
    if (GetFileAttributesW(target.c_str()) == INVALID_FILE_ATTRIBUTES)
    {
        log("Modern prompt archive missing; rerun setup");
        return true;
    }
    if (identical(archive, target))
    {
        log(family == L"xboxseries" ? "Modern Xbox prompt archive active"
                                    : "Modern PlayStation prompt archive active");
        return true;
    }
    bool known = false;
    for (auto p : {L"xboxseries", L"ps3", L"ps4", L"ps5"})
        if (identical(archive, variant(p)))
        {
            known = true;
            break;
        }
    if (!known)
    {
        log("UI archive not a recognized InfinityFix variant; preserving current file");
        return true;
    }
    auto temp = archive + L".infinityfix-swap-" + std::to_wstring(GetCurrentProcessId());
    if (CopyFileW(target.c_str(), temp.c_str(), FALSE) &&
        MoveFileExW(temp.c_str(), archive.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
    {
        log(family == L"xboxseries" ? "Modern Xbox prompt archive activated on disk"
                                    : "Modern PlayStation prompt archive activated on disk");
        return true;
    }
    DeleteFileW(temp.c_str());
    redirect = target;
    log("UI archive swap failed; attempting read-only redirect");
    return false;
}

HANDLE WINAPI fileW(LPCWSTR p, DWORD a, DWORD s, LPSECURITY_ATTRIBUTES sa, DWORD c, DWORD f, HANDLE t)
{
    try
    {
        if (auto r = replacement(p, a, c))
        {
            auto h = realW(r, a, s, sa, c, f, t);
            if (h != INVALID_HANDLE_VALUE)
                return h;
        }
    }
    catch (...)
    {
    }
    return realW(p, a, s, sa, c, f, t);
}

HANDLE WINAPI fileA(LPCSTR p, DWORD a, DWORD s, LPSECURITY_ATTRIBUTES sa, DWORD c, DWORD f, HANDLE t)
{
    try
    {
        if (p)
        {
            int n = MultiByteToWideChar(CP_ACP, 0, p, -1, nullptr, 0);
            if (n > 0 && n < 32768)
            {
                std::wstring w(n, L'\0');
                MultiByteToWideChar(CP_ACP, 0, p, -1, w.data(), n);
                if (auto r = replacement(w.c_str(), a, c))
                {
                    auto h = realW(r, a, s, sa, c, f, t);
                    if (h != INVALID_HANDLE_VALUE)
                        return h;
                }
            }
        }
    }
    catch (...)
    {
    }
    return realA(p, a, s, sa, c, f, t);
}

bool load()
{
    auto p = root + L"\\SDL2.dll";
    sdl = LoadLibraryExW(p.c_str(), nullptr, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!sdl)
        return false;
#define LOAD(member, name)                                                                                   \
    api.member = reinterpret_cast<decltype(api.member)>(GetProcAddress(sdl, name));                          \
    if (!api.member)                                                                                         \
    return false
    LOAD(init, "SDL_InitSubSystem");
    LOAD(num, "SDL_NumJoysticks");
    LOAD(is, "SDL_IsGameController");
    LOAD(open, "SDL_GameControllerOpen");
    LOAD(close, "SDL_GameControllerClose");
    LOAD(attached, "SDL_GameControllerGetAttached");
    LOAD(type, "SDL_GameControllerGetType");
    LOAD(product, "SDL_GameControllerGetProduct");
    LOAD(update, "SDL_GameControllerUpdate");
    LOAD(axis, "SDL_GameControllerGetAxis");
    LOAD(button, "SDL_GameControllerGetButton");
    LOAD(indexid, "SDL_JoystickGetDeviceInstanceID");
    LOAD(joystick, "SDL_GameControllerGetJoystick");
    LOAD(instance, "SDL_JoystickInstanceID");
    LOAD(eventstate, "SDL_GameControllerEventState");
    LOAD(joystickeventstate, "SDL_JoystickEventState");
#undef LOAD
    api.rumble = reinterpret_cast<decltype(api.rumble)>(GetProcAddress(sdl, "SDL_GameControllerRumble"));
    if (api.init(0x00002000u) != 0)
        return false;
    api.eventstate(0);
    api.joystickeventstate(0);
    return true;
}
}

void Initialize(BYTE *base, const std::wstring &ini, Logger logger, int edition)
{
    log = logger;
    root = std::filesystem::path(ini).parent_path().wstring();
    archive = root + L"\\assets\\ui\\ui.zip";
    wchar_t backend[32]{};
    GetPrivateProfileStringW(L"Controllers", L"Backend", L"Auto", backend, 32, ini.c_str());
    detectionSDL = load();
    bool sony = false;
    if (detectionSDL)
    {
        api.update();
        scan(true);
        for (auto &slot : slots)
            if (slot.p && (std::strcmp(slot.family, "ps3") == 0 || std::strcmp(slot.family, "ps4") == 0 ||
                           std::strcmp(slot.family, "ps5") == 0))
                sony = true;
    }

    useSDL = detectionSDL && (!_wcsicmp(backend, L"SDL") || (!_wcsicmp(backend, L"Auto") && sony));
    const DWORD stateRva = edition == 3   ? 0x16e3488
                           : edition == 2 ? 0x116f48c
                                          : 0xe54438,
                capsRva = edition == 3   ? 0x16e348c
                          : edition == 2 ? 0x116f488
                                         : 0xe54434,
                rumbleRva = edition == 3   ? 0x16e3490
                            : edition == 2 ? 0x116f490
                                           : 0xe5443c;
    if (useSDL)
    {
        bool a = set(base, stateRva, state, nativeState), b = false, c = false;
        if (a)
            b = set(base, capsRva, caps, nativeCaps);
        if (b)
            c = set(base, rumbleRva, rumble, nativeRumble);
        if (!c)
        {
            if (a)
                restore(base, stateRva, nativeState);
            if (b)
                restore(base, capsRva, nativeCaps);
            useSDL = false;
        }
        else
            log("SDL2 controller backend installed");
    }
    if (!useSDL)
        log("Native XInput retained");
    if (!detectionSDL)
        log("SDL2 unavailable; modern Xbox prompts remain installed");

    const DWORD fileWRva = edition == 3   ? 0x16e31a8
                           : edition == 2 ? 0x116f1e8
                                          : 0xe541d8,
                fileARva = edition == 3   ? 0x16e321c
                           : edition == 2 ? 0x116f148
                                          : 0xe5416c;
    if (!activateProfile())
    {
        bool a = set(base, fileWRva, fileW, realW);
        bool b = a && set(base, fileARva, fileA, realA);
        if (!b)
        {
            if (a)
                restore(base, fileWRva, realW);
            log("Prompt asset redirect unavailable");
        }
        else
            log("Prompt asset redirect hook installed");
    }
}

const char *Family(unsigned i)
{
    std::lock_guard<std::mutex> g(lock);
    return detectionSDL && i < slots.size() ? slots[i].family : "unknown";
}
}
