#pragma once
#include <windows.h>
#include <string>

namespace DisplayRecovery
{
void Begin(const std::wstring &ini, bool &safe);
bool Stage();
void QueueLive();
bool HasLiveRequest();
bool TakeLiveRequest();
bool ActivateLive();
void ReadyLive();
enum class LiveResult
{
    Waiting,
    Confirmed,
    Revert
};
LiveResult PollLive();
bool FinishLiveRollback();
void SetLogger(void (*logger)(const char *));
void Presented(HWND window);
}
