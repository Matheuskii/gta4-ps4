#pragma once

#include <cstdint>

namespace rex::system { class XObject; }
namespace rex::system::ps4_diag {
// Owned by the thread that releases a semaphore after a long render wait.
struct ProducerWait {
  bool armed = false;
  int64_t end_ns = 0;
  uint64_t duration_us = 0;
  uint32_t caller = 0, handle = 0, count = 0, type = 0;
  int64_t end_cpu_us = -1;
  uint32_t satisfied_handle = 0;  // Successful WaitAny, zero if unavailable.
};
inline thread_local ProducerWait producer_wait{};
inline thread_local uint32_t signal_site = 0;
enum class SignalKind : uint8_t { kSet, kPulse, kReleaseAttempt, kSignalAndWait };
void NoteObjectSignal(XObject* object, SignalKind kind);
void FlushObjectSignals();
void FlushSlowSignals();
}  // namespace rex::system::ps4_diag
