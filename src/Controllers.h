#pragma once
#include <windows.h>
#include <string>

namespace ControllerFix
{
using Logger = void (*)(const char *);
void Initialize(BYTE *image, const std::wstring &ini, Logger logger, int edition = 1);
const char *Family(unsigned slot);
}
