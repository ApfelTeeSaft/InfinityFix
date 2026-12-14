#pragma once
#include <windows.h>
#include <string>

namespace QualityOfLife
{
void Initialize(const std::wstring &ini, int edition, void (*logger)(const char *));
void OpenExporter();
void OpenImporter();
void Tick(HWND window, bool focused);
}
