#include "RuntimePolicy.h"
#include <cassert>

using RuntimePolicy::CanSkipLogo;
static_assert(!CanSkipLogo(false, false, false, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(true, true, false, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, true, 5000, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, false, 999, 1000, 3, 100));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 0, 0));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 1, 100));
static_assert(!CanSkipLogo(false, true, false, 1000, 1000, 2, 100));
static_assert(CanSkipLogo(false, true, false, 1000, 1000, 3, 100));
static_assert(CanSkipLogo(false, true, false, 2000, 2000, 60, 100));
static_assert(!CanSkipLogo(false, true, false, 2000, 2000, 100, 100));
static_assert(!CanSkipLogo(false, true, false, 2000, 2000, 101, 100));

using RuntimePolicy::DesktopSize;
static_assert(DesktopSize(true, 1280, 720, 3440, 1440).width == 3440);
static_assert(DesktopSize(true, 1280, 720, 3440, 1440).height == 1440);
static_assert(DesktopSize(false, 1280, 720, 1900, 1000).width == 1280);
static_assert(DesktopSize(false, 1280, 720, 1900, 1000).height == 720);
static_assert(DesktopSize(false, 2560, 1440, 1900, 1000).width == 1777);
static_assert(DesktopSize(false, 2560, 1440, 1900, 1000).height == 1000);
static_assert(DesktopSize(false, 2560, 1440, 1600, 1200).width == 1600);
static_assert(DesktopSize(false, 2560, 1440, 1600, 1200).height == 900);
static_assert(DesktopSize(false, 0, 0, 1920, 1080).width == 1280);
static_assert(DesktopSize(false, 0, 0, 1920, 1080).height == 720);
static_assert(DesktopSize(false, 1280, 720, 0, 0).width == 0);

int main()
{
    assert(CanSkipLogo(false, true, false, 0, 0, 3, 100));
}
