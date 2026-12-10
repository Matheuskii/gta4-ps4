#pragma once
#include <cstdint>
#include <orbis/libkernel.h>

namespace rex::ps4_diag {
// The Orbis POSIX shim may return wall time for thread CPU clock IDs.
extern "C" int ReadCpuClock(clockid_t, timespec*) asm("sceKernelClockGettime");
inline int64_t ThreadCpuMicros() {
  static thread_local const clockid_t clock = [] {
    clockid_t id{};
    return scePthreadGetcpuclockid(scePthreadSelf(), &id) == 0 ? id : clockid_t(-1);
  }();
  timespec t{};
  if (clock == clockid_t(-1) || ReadCpuClock(clock, &t) != 0) return -1;
  return int64_t(t.tv_sec) * 1000000 + t.tv_nsec / 1000;
}
}  // namespace rex::ps4_diag
