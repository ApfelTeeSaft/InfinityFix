#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "QualityOfLife.h"
#include <mmdeviceapi.h>
#include <audiopolicy.h>
#include <audioclient.h>
#include <algorithm>
#include <mutex>
#include <wrl/client.h>
#include <filesystem>
#include <map>
#include <string>

namespace QualityOfLife
{
namespace
{
using Microsoft::WRL::ComPtr;
std::wstring iniPath;
int gameEdition = 0;
bool muteUnfocused = false;
HANDLE exporter = nullptr;
std::mutex exportLock;
std::map<std::wstring, BOOL> originalMute;
ULONGLONG lastAudio = 0;
bool previousKey = false;
void (*log)(const char *) = nullptr;
std::mutex tickLock;

HANDLE launch(bool automatic, bool importing = false)
{
    wchar_t python[32768]{};
    const auto directory = std::filesystem::path(iniPath).parent_path();
    const auto runtime = directory / L"InfinityFixRuntime.ini";
    GetPrivateProfileStringW(L"Runtime", L"Python", L"", python, 32768, runtime.c_str());
    const auto script = directory / L"InfinityFixBackups.py";
    if (!python[0] || !std::filesystem::is_regular_file(python) || !std::filesystem::is_regular_file(script))
        return nullptr;
    std::wstring command = L"\"" + std::wstring(python) + L"\" \"" + script.wstring() + L"\" " +
                           std::to_wstring(gameEdition) + (automatic ? L" --automatic" : importing ? L" --import" : L" --export");
    if (automatic)
    {
        const int keep = std::clamp(static_cast<int>(GetPrivateProfileIntW(L"Backups", L"Retention", 14, iniPath.c_str())), 1, 90);
        command += L" --retention " + std::to_wstring(keep);
    }
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(python, command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                        script.parent_path().c_str(), &startup, &process))
        return nullptr;
    if (!automatic)
        AllowSetForegroundWindow(process.dwProcessId);
    CloseHandle(process.hThread);
    return process.hProcess;
}

void updateAudio(bool focused)
{
    const HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(init) && init != RPC_E_CHANGED_MODE)
        return;
    {
        ComPtr<IMMDeviceEnumerator> enumerator;
        ComPtr<IMMDevice> device;
        ComPtr<IAudioSessionManager2> manager;
        ComPtr<IAudioSessionEnumerator> sessions;
        if (SUCCEEDED(CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                       IID_PPV_ARGS(enumerator.GetAddressOf()))) &&
            SUCCEEDED(enumerator->GetDefaultAudioEndpoint(eRender, eMultimedia, device.GetAddressOf())) &&
            SUCCEEDED(device->Activate(__uuidof(IAudioSessionManager2), CLSCTX_ALL, nullptr,
                                       reinterpret_cast<void **>(manager.GetAddressOf()))) &&
            SUCCEEDED(manager->GetSessionEnumerator(sessions.GetAddressOf())))
        {
            int count = 0;
            if (SUCCEEDED(sessions->GetCount(&count)))
            {
                for (int i = 0; i < count; ++i)
                {
                    ComPtr<IAudioSessionControl> control;
                    ComPtr<IAudioSessionControl2> session;
                    ComPtr<ISimpleAudioVolume> volume;
                    DWORD pid = 0;
                    if (FAILED(sessions->GetSession(i, control.GetAddressOf())) ||
                        FAILED(control.As(&session)) || FAILED(session->GetProcessId(&pid)) ||
                        pid != GetCurrentProcessId() || FAILED(session.As(&volume)))
                        continue;
                    LPWSTR raw = nullptr;
                    if (FAILED(session->GetSessionInstanceIdentifier(&raw)) || !raw)
                        continue;
                    std::wstring id(raw);
                    CoTaskMemFree(raw);
                    auto previous = originalMute.find(id);
                    if (!focused && previous == originalMute.end())
                    {
                        BOOL muted = FALSE;
                        if (SUCCEEDED(volume->GetMute(&muted)) && SUCCEEDED(volume->SetMute(TRUE, nullptr)))
                            originalMute.emplace(id, muted);
                    }
                    else if (focused && previous != originalMute.end())
                    {
                        if (SUCCEEDED(volume->SetMute(previous->second, nullptr)))
                            originalMute.erase(previous);
                    }
                }
            }
        }
    }
    if (SUCCEEDED(init))
        CoUninitialize();
}
}

void Initialize(const std::wstring &ini, int edition, void (*logger)(const char *))
{
    log = logger;
    iniPath = ini;
    gameEdition = edition;
    muteUnfocused = GetPrivateProfileIntW(L"Graphics", L"MuteUnfocused", 0, ini.c_str()) != 0;
    if (!GetPrivateProfileIntW(L"Backups", L"Automatic", 1, ini.c_str()))
        return;
    try
    {
        HANDLE process = launch(true);
        if (!process)
        {
            log("Automatic save backup helper unavailable");
            return;
        }
        const DWORD wait = WaitForSingleObject(process, 30000);
        DWORD result = 1;
        if (wait == WAIT_OBJECT_0)
            GetExitCodeProcess(process, &result);
        else if (wait == WAIT_TIMEOUT)
        {
            TerminateProcess(process, 1);
            WaitForSingleObject(process, 1000);
        }
        CloseHandle(process);
        log(result == 0 ? "Automatic save backup check completed" : "Automatic save backup failed or timed out");
    }
    catch (...)
    {
        log("Automatic save backup initialization failed");
    }
}

void OpenBackupDialog(bool importing)
{
    std::lock_guard<std::mutex> lock(exportLock);
    try
    {
        if (exporter && WaitForSingleObject(exporter, 0) == WAIT_TIMEOUT)
            return;
        if (exporter)
        {
            CloseHandle(exporter);
            exporter = nullptr;
        }
        exporter = launch(false, importing);
        if (!exporter)
            MessageBoxW(nullptr, L"Backup helper unavailable. Reinstall InfinityFix with setup.bat.",
                        L"InfinityFix", MB_OK | MB_ICONWARNING);
    }
    catch (...)
    {
        MessageBoxW(nullptr, L"Could not open the backup dialog.", L"InfinityFix", MB_OK | MB_ICONWARNING);
    }
}

void OpenExporter()
{
    OpenBackupDialog(false);
}

void OpenImporter()
{
    OpenBackupDialog(true);
}

void Tick(HWND, bool focused)
{
    std::lock_guard<std::mutex> lock(tickLock);
    const bool key = focused && (GetAsyncKeyState(VK_CONTROL) & 0x8000) &&
                     (GetAsyncKeyState(VK_SHIFT) & 0x8000) && (GetAsyncKeyState(VK_F10) & 0x8000);
    if (key && !previousKey)
        OpenExporter();
    previousKey = key;
    const ULONGLONG now = GetTickCount64();
    if (now - lastAudio >= 500)
    {
        lastAudio = now;
        muteUnfocused = GetPrivateProfileIntW(L"Graphics", L"MuteUnfocused", 0, iniPath.c_str()) != 0;
        const bool audible = focused || !muteUnfocused;
        if (!audible || !originalMute.empty())
        {
            try
            {
                updateAudio(audible);
            }
            catch (...)
            {
                log("Audio focus update failed");
            }
        }
    }
}
}
