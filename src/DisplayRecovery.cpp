#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "DisplayRecovery.h"
#include <atomic>
#include <objbase.h>
#include <cwctype>
#include <mutex>
#include <filesystem>
#include <iterator>
#include <string>

namespace DisplayRecovery
{
namespace
{
const wchar_t *const keys[] = {L"WindowMode", L"Width", L"Height", L"Monitor", L"RefreshRate", L"DPIAware"};
constexpr wchar_t missing[] = L"__missing__";
std::wstring iniPath, stagedPath, activePath, token;
std::mutex stageLock;
const char *status = nullptr;
void (*log)(const char *) = nullptr;
std::atomic<ULONGLONG> firstPresent{0};
std::atomic<bool> launched{false};
bool trial = false, liveTrial = false, liveReady = false;
std::atomic<bool> liveRequest{false};
ULONGLONG liveDeadline = 0;

bool exists(const std::wstring &path)
{
    const DWORD attributes = GetFileAttributesW(path.c_str());
    return attributes != INVALID_FILE_ATTRIBUTES && !(attributes & FILE_ATTRIBUTE_DIRECTORY);
}

std::wstring read(const std::wstring &path, const wchar_t *section, const wchar_t *key)
{
    wchar_t text[128]{};
    GetPrivateProfileStringW(section, key, L"", text, static_cast<DWORD>(std::size(text)), path.c_str());
    return text;
}

bool validToken(const std::wstring &value)
{
    return value.size() == 32 && value.find_first_not_of(L"0123456789abcdef") == std::wstring::npos;
}

bool validJournal(const std::wstring &path)
{
    if (!validToken(read(path, L"Trial", L"Token")))
        return false;
    for (const auto key : keys)
        if (read(path, L"Graphics", key).empty())
            return false;
    return true;
}

bool restore(const std::wstring &path)
{
    if (!validJournal(path))
        return false;
    for (const auto key : keys)
    {
        const auto value = read(path, L"Graphics", key);
        if (!WritePrivateProfileStringW(L"Graphics", key, value == missing ? nullptr : value.c_str(), iniPath.c_str()))
            return false;
    }
    WritePrivateProfileStringW(nullptr, nullptr, nullptr, iniPath.c_str());
    return DeleteFileW(path.c_str()) != FALSE;
}
}

void Begin(const std::wstring &ini, bool &safe)
{
    iniPath = ini;
    const auto directory = std::filesystem::path(ini).parent_path();
    stagedPath = (directory / L"InfinityFixDisplay.pending.ini").wstring();
    activePath = (directory / L"InfinityFixDisplay.active.ini").wstring();
    DeleteFileW((activePath + L".reject").c_str());
    DeleteFileW((activePath + L".accept").c_str());
    if (exists(activePath))
    {
        if (!restore(activePath))
        {
            safe = true;
            status = "Display recovery failed; graphics overrides disabled";
            return;
        }
        status = "Unconfirmed display trial restored";
        if (exists(stagedPath))
        {
            safe = true;
            status = "Multiple display journals found; graphics overrides disabled";
        }
        return;
    }
    if (!exists(stagedPath))
        return;
    if (safe)
    {
        status = restore(stagedPath) ? "Safe launch restored pending display trial" : "Pending display trial recovery failed";
        return;
    }
    if (!validJournal(stagedPath) || !MoveFileExW(stagedPath.c_str(), activePath.c_str(), MOVEFILE_WRITE_THROUGH))
    {
        safe = true;
        status = "Could not activate display trial; graphics overrides disabled";
        return;
    }
    token = read(activePath, L"Trial", L"Token");
    trial = true;
    status = "Display trial active; confirmation required";
}

bool Stage()
{
    std::lock_guard<std::mutex> guard(stageLock);
    if (iniPath.empty() || exists(activePath))
        return false;
    if (exists(stagedPath))
        return validJournal(stagedPath);

    GUID id{};
    wchar_t text[40]{};
    if (FAILED(CoCreateGuid(&id)) || !StringFromGUID2(id, text, static_cast<int>(std::size(text))))
        return false;
    std::wstring journalToken;
    for (wchar_t c : text)
        if (c != L'{' && c != L'}' && c != L'-' && c != L'\0')
            journalToken += static_cast<wchar_t>(std::towlower(c));
    if (!validToken(journalToken))
        return false;

    std::wstring content = L"[Trial]\nToken=" + journalToken + L"\n[Graphics]\n";
    for (const auto key : keys)
    {
        wchar_t value[128]{};
        const auto length = GetPrivateProfileStringW(L"Graphics", key, missing, value,
                                                     static_cast<DWORD>(std::size(value)), iniPath.c_str());
        if (length >= std::size(value) - 1)
            return false;
        if (!length)
            content += std::wstring(key) + L"=" + missing + L"\n";
        else
        {
            for (DWORD i = 0; i < length; ++i)
                if (value[i] < 32 || value[i] > 126)
                    return false;
            content += std::wstring(key) + L"=" + value + L"\n";
        }
    }
    const std::string bytes(content.begin(), content.end());
    const std::wstring temporary = stagedPath + L"." + journalToken + L".tmp";
    HANDLE file = CreateFileW(temporary.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE)
        return false;
    DWORD written = 0;
    const DWORD size = static_cast<DWORD>(bytes.size());
    const bool saved = WriteFile(file, bytes.data(), size, &written, nullptr) && written == size && FlushFileBuffers(file);
    CloseHandle(file);
    const bool staged = saved && validJournal(temporary) &&
                        MoveFileExW(temporary.c_str(), stagedPath.c_str(), MOVEFILE_WRITE_THROUGH);
    if (!staged)
        DeleteFileW(temporary.c_str());
    if (staged && log)
        log("Native display setting: previous configuration saved for next-launch trial");
    return staged;
}

void QueueLive()
{
    liveRequest = true;
}

bool HasLiveRequest()
{
    return liveRequest.load();
}

bool TakeLiveRequest()
{
    return liveRequest.exchange(false);
}

bool ActivateLive()
{
    std::lock_guard<std::mutex> guard(stageLock);
    if (exists(activePath) || !validJournal(stagedPath) ||
        !MoveFileExW(stagedPath.c_str(), activePath.c_str(), MOVEFILE_WRITE_THROUGH))
        return false;
    token = read(activePath, L"Trial", L"Token");
    DeleteFileW((activePath + L".reject").c_str());
    DeleteFileW((activePath + L".accept").c_str());
    trial = liveTrial = true;
    liveReady = false;
    liveDeadline = GetTickCount64() + 12000;
    firstPresent = 0;
    launched = false;
    return true;
}

void ReadyLive()
{
    std::lock_guard<std::mutex> guard(stageLock);
    if (liveTrial && !liveReady)
    {
        liveReady = true;
        liveDeadline = GetTickCount64() + 20000;
        firstPresent = GetTickCount64();
    }
}

LiveResult PollLive()
{
    std::lock_guard<std::mutex> guard(stageLock);
    if (!liveTrial)
        return LiveResult::Waiting;
    if (!exists(activePath))
    {
        trial = liveTrial = liveReady = false;
        return LiveResult::Confirmed;
    }
    if (read(activePath + L".reject", L"Trial", L"Token") == token || GetTickCount64() >= liveDeadline)
    {
        trial = liveReady = false;
        const auto rejected = activePath + L".reject";
        WritePrivateProfileStringW(L"Trial", L"Token", token.c_str(), rejected.c_str());
        WritePrivateProfileStringW(nullptr, nullptr, nullptr, rejected.c_str());
        return LiveResult::Revert;
    }
    if (liveReady && read(activePath + L".accept", L"Trial", L"Token") == token && DeleteFileW(activePath.c_str()))
    {
        DeleteFileW((activePath + L".accept").c_str());
        trial = liveTrial = liveReady = false;
        return LiveResult::Confirmed;
    }
    return LiveResult::Waiting;
}

bool FinishLiveRollback()
{
    std::lock_guard<std::mutex> guard(stageLock);
    trial = liveTrial = liveReady = false;
    DeleteFileW((activePath + L".reject").c_str());
    DeleteFileW((activePath + L".accept").c_str());
    return restore(activePath);
}

void SetLogger(void (*logger)(const char *))
{
    log = logger;
    if (status)
        log(status);
}

void Presented(HWND window)
{
    std::lock_guard<std::mutex> guard(stageLock);
    if (!trial || (liveTrial && !liveReady) || launched.load() || !window || !IsWindowVisible(window) || IsIconic(window))
        return;
    const auto now = GetTickCount64();
    ULONGLONG start = firstPresent.load();
    if (!start)
    {
        firstPresent.compare_exchange_strong(start, now);
        return;
    }
    if (now - start < (liveTrial ? 100u : 3000u) || launched.exchange(true))
        return;
    try
    {
        const auto directory = std::filesystem::path(iniPath).parent_path();
        const auto runtime = directory / L"InfinityFixRuntime.ini";
        const auto helper = directory / L"InfinityFixDisplayTrial.py";
        wchar_t python[32768]{};
        GetPrivateProfileStringW(L"Runtime", L"Python", L"", python, static_cast<DWORD>(std::size(python)), runtime.c_str());
        if (!python[0] || !std::filesystem::is_regular_file(python) || !std::filesystem::is_regular_file(helper))
        {
            if (log)
                log("Display confirmation helper missing; previous settings will be restored next launch");
            return;
        }
        std::wstring command = L"\"" + std::wstring(python) + L"\" \"" + helper.wstring() + L"\" \"" + activePath + L"\" " + token + L" " + std::to_wstring(GetCurrentProcessId()) + (liveTrial ? L" live" : L"");
        STARTUPINFOW startup{};
        startup.cb = sizeof(startup);
        PROCESS_INFORMATION process{};
        if (!CreateProcessW(python, command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, directory.c_str(), &startup, &process))
        {
            if (log)
                log("Display confirmation launch failed; previous settings will be restored next launch");
            return;
        }
        AllowSetForegroundWindow(process.dwProcessId);
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
    }
    catch (...)
    {
        if (log)
            log("Display confirmation unavailable; previous settings will be restored next launch");
    }
}
}
