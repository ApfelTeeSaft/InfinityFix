#include "RuntimePolicy.h"
#include <cassert>

using RuntimePolicy::CanSkipLogo;
static_assert(!CanSkipLogo(false, false, false, 5000, 2000, 1, 2));
static_assert(!CanSkipLogo(true, true, false, 5000, 2000, 1, 2));
static_assert(!CanSkipLogo(false, true, true, 5000, 2000, 1, 2));
static_assert(!CanSkipLogo(false, true, false, 1999, 2000, 1, 2));
static_assert(!CanSkipLogo(false, true, false, 2000, 2000, 1, 1));
static_assert(CanSkipLogo(false, true, false, 2000, 2000, 1, 2));
static_assert(!CanSkipLogo(false, true, false, 2500, 3000, 1, 2));
static_assert(CanSkipLogo(false, true, false, 3000, 3000, 1, 2));

int main()
{
    assert(CanSkipLogo(false, true, false, 2000, 2000, UINT32_MAX, 0));
}
