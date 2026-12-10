#pragma once

#include <atomic>
#include <rex/ps4_thread_cpu.h>

namespace rex::audio::ps4 {
// Sample on the thread being measured. Exchange the accumulated deltas on the
// output thread. At a window boundary up to 31 callbacks may carry over.
inline std::atomic<int64_t> callback_cpu_us{0}, mix_cpu_us{0};
inline void SampleCpu(std::atomic<int64_t>& total) {
  static thread_local unsigned sequence = 0;
  static thread_local int64_t previous = -1;
  if ((sequence++ & 31u) != 0) return;
  const int64_t now = rex::ps4_diag::ThreadCpuMicros();
  if (previous >= 0 && now >= previous) total.fetch_add(now - previous, std::memory_order_relaxed);
  previous = now;
}
}  // namespace rex::audio::ps4
