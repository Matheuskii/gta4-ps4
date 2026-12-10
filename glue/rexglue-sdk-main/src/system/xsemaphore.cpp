/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2022 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 *
 * @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
 */

#include <rex/logging.h>
#include <rex/stream.h>
#include <rex/system/xsemaphore.h>
#if REX_PLATFORM_PS4
#include <rex/frame_stats.h>
#include <rex/cvar.h>
#include "ps4_producer_wait.h"
#include <rex/ps4_frame_timing.h>
#include <rex/ps4_thread_cpu.h>
#include <array>
#include <mutex>
REXCVAR_DEFINE_BOOL(ps4_semaphore_history, true, "PS4",
                    "Record the preceding kernel wait of a thread that wakes a stalled renderer");
#include <rex/system/thread_state.h>
#include <rex/system/xthread.h>
#endif

namespace rex::system {

#if REX_PLATFORM_PS4
namespace ps4_diag {
namespace {
struct Signal {
  uint32_t last_present, handle, thread, caller, site;
  int32_t count, previous;
  int64_t render_wait_us, wait_age_us, cpu_since_wait_us;
  ProducerWait wait;
};
struct SignalBatch {
  std::array<Signal, 64> entries{};
  size_t count = 0, dropped = 0;
};
std::mutex signals_mutex;
SignalBatch signals;
void RecordSignal(const Signal& signal) {
  std::lock_guard lock(signals_mutex);
  if (signals.count < signals.entries.size()) signals.entries[signals.count++] = signal;
  else ++signals.dropped;
}
}  // namespace
void FlushSlowSignals() {
  SignalBatch batch;
  {
    std::lock_guard lock(signals_mutex);
    batch = signals;
    signals.count = signals.dropped = 0;
  }
  for (size_t i = 0; i < batch.count; ++i) {
    const auto& s = batch.entries[i];
    REXLOG_WARN("ps4 semaphore release: handle={:08X} guest-thread={:08X} caller={:08X} "
                "release-count={} previous-count={} render-wait-at-release={}us last-present={} "
                "producer-site={:08X} preceding-wait={:08X} type={} objects={} wait-caller={:08X} "
                "wait-us={} ended-before-signal-us={} producer-cpu-since-wait-us={} wait-any-selected={:08X}",
                s.handle, s.thread, s.caller, s.count, s.previous, s.render_wait_us, s.last_present,
                s.site, s.wait.handle, s.wait.type, s.wait.count, s.wait.caller,
                s.wait.duration_us, s.wait_age_us, s.cpu_since_wait_us, s.wait.satisfied_handle);
  }
  if (batch.dropped) REXLOG_WARN("ps4 semaphore samples dropped: {}", batch.dropped);
}
}  // namespace ps4_diag
#endif

XSemaphore::XSemaphore(KernelState* kernel_state) : XObject(kernel_state, kObjectType) {}

XSemaphore::~XSemaphore() = default;

bool XSemaphore::Initialize(int32_t initial_count, int32_t maximum_count) {
  assert_false(semaphore_);

  CreateNative(sizeof(X_KSEMAPHORE));

  maximum_count_ = maximum_count;
  semaphore_ = rex::thread::Semaphore::Create(initial_count, maximum_count);
  return !!semaphore_;
}

bool XSemaphore::InitializeNative(void* native_ptr, X_DISPATCH_HEADER* header) {
  assert_false(semaphore_);

  auto semaphore = reinterpret_cast<X_KSEMAPHORE*>(native_ptr);
  maximum_count_ = semaphore->limit;
  semaphore_ = rex::thread::Semaphore::Create(semaphore->header.signal_state, semaphore->limit);
  return !!semaphore_;
}

bool XSemaphore::ReleaseSemaphore(int32_t release_count, int32_t* out_previous_count) {
  int32_t previous_count = 0;
#if REX_PLATFORM_PS4
  // Sample before signalling: the render thread may immediately resume and clear its timestamp.
  const int64_t start = render_wait_start_ns_.load(std::memory_order_relaxed);
  const int64_t elapsed_ns = start ? rex::frame_stats::NowNs() - start : 0;
#endif
  // The woken thread may present before Release returns.
#if REX_PLATFORM_PS4
  const uint32_t last_present = elapsed_ns >= 100000000 ?
      uint32_t(rex::ps4_frame_timing::last_present.load(std::memory_order_relaxed) >> 32) : 0;
#endif
#if REX_PLATFORM_PS4
  ps4_diag::NoteObjectSignal(this, ps4_diag::SignalKind::kReleaseAttempt);
#endif
  Ps4NoteSignal();
  bool success = semaphore_->Release(release_count, &previous_count);
#if REX_PLATFORM_PS4
  if (success && elapsed_ns >= 100000000) {
    auto* thread = XThread::GetCurrentThread();
    auto* state = thread ? thread->thread_state() : nullptr;
    const uint32_t caller = state && state->context() ? uint32_t(state->context()->lr) : 0;
    const bool detailed = REXCVAR_GET(ps4_semaphore_history);
    const auto wait = detailed ? ps4_diag::producer_wait : ps4_diag::ProducerWait{};
    const int64_t cpu = wait.end_cpu_us >= 0 ? rex::ps4_diag::ThreadCpuMicros() : -1;
    ps4_diag::RecordSignal({last_present, handle(), thread ? thread->handle() : 0,
        caller, detailed ? ps4_diag::signal_site : 0, release_count, previous_count,
        elapsed_ns / 1000, wait.end_ns ? (start + elapsed_ns - wait.end_ns) / 1000 : -1,
        wait.end_cpu_us >= 0 && cpu >= wait.end_cpu_us ? cpu - wait.end_cpu_us : -1, wait});
    if (detailed) ps4_diag::producer_wait.armed = true;
  }
#endif
  if (out_previous_count) {
    *out_previous_count = previous_count;
  }
  return success;
}

bool XSemaphore::Save(stream::ByteStream* stream) {
  if (!SaveObject(stream)) {
    return false;
  }

  // Get the free number of slots from the semaphore.
  uint32_t free_count = 0;
  while (rex::thread::Wait(semaphore_.get(), false, std::chrono::milliseconds(0)) ==
         rex::thread::WaitResult::kSuccess) {
    free_count++;
  }

  REXSYS_DEBUG("XSemaphore {:08X} (count {}/{})", handle(), free_count, maximum_count_);

  // Restore the semaphore back to its previous count.
  semaphore_->Release(free_count, nullptr);

  stream->Write(maximum_count_);
  stream->Write(free_count);

  return true;
}

object_ref<XSemaphore> XSemaphore::Restore(KernelState* kernel_state, stream::ByteStream* stream) {
  auto sem = new XSemaphore(nullptr);
  sem->kernel_state_ = kernel_state;

  if (!sem->RestoreObject(stream)) {
    return nullptr;
  }

  sem->maximum_count_ = stream->Read<uint32_t>();
  auto free_count = stream->Read<uint32_t>();
  REXSYS_DEBUG("XSemaphore {:08X} (count {}/{})", sem->handle(), free_count, sem->maximum_count_);

  sem->semaphore_ = rex::thread::Semaphore::Create(free_count, sem->maximum_count_);
  assert_not_null(sem->semaphore_);

  return object_ref<XSemaphore>(sem);
}

}  // namespace rex::system
