#pragma once
#include <windows.h>
#include <string>

namespace NativeMenu
{
using Logger = void (*)(const char *);
bool Initialize(BYTE *image, const std::wstring &ini, Logger logger, int edition = 1);
}
