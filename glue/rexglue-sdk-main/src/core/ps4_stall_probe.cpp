#include <rex/ps4_stall_probe.h>
#if REX_PLATFORM_PS4
#include <array>
#include <atomic>
#include <chrono>
#include <mutex>
#include <thread>
#include <sys/resource.h>
#include <orbis/libkernel.h>
#include <rex/chrono/clock.h>
#include <rex/cvar.h>
#include <rex/logging.h>
extern "C" int32_t ps4_probe_threadid(void) asm("scePthreadGetthreadid");

REXCVAR_DEFINE_BOOL(ps4_stall_probe, false, "PS4",
                    "Opt-in heartbeat and slow-region diagnostics; off for gameplay");
namespace rex::ps4_probe {
namespace {
using rex::chrono::Clock;
constexpr size_t kCapacity = 2048;
constexpr uint64_t kThresholdUs[] = {50000, 100000, 20000, 100000, 5000, 5000, 5000, 20000};
constexpr const char* kNames[] = {"heartbeat", "recorder", "texture", "mixer", "dmem-wait",
                                 "dmem-commit", "large-map", "file-read"};
static_assert(sizeof(kThresholdUs) / sizeof(*kThresholdUs) == size_t(Kind::kCount));
struct Event {
  uint64_t t0 = 0, duration = 0, id = 0, aux = 0;
  Kind kind = Kind::kHeartbeat;
  int32_t tid = 0, cpu0 = -1, cpu1 = -1;
  int8_t who = -1;
  Usage delta{};
};
std::atomic<bool> enabled{false};
std::atomic<int> usage_scope{-1};
std::atomic<uint64_t> dropped{0};
uint64_t freq = 0, origin = 0;
std::mutex event_mutex;
std::array<Event, kCapacity> events{};
size_t head = 0, count = 0;
std::thread heartbeat;
uint64_t Us(uint64_t ticks) { return freq ? uint64_t((__uint128_t(ticks) * 1000000u) / freq) : 0; }
bool ReadUsage(int who, Usage& out) {
  rusage ru{};
  if (getrusage(who, &ru) != 0) return false;
  out = {int64_t(ru.ru_utime.tv_sec)*1000000 + ru.ru_utime.tv_usec,
         int64_t(ru.ru_stime.tv_sec)*1000000 + ru.ru_stime.tv_usec,
         ru.ru_minflt, ru.ru_majflt, ru.ru_nvcsw, ru.ru_nivcsw};
  return true;
}
Usage Delta(const Usage& a, const Usage& b) {
  return {a.utime_us-b.utime_us, a.stime_us-b.stime_us, a.minflt-b.minflt,
          a.majflt-b.majflt, a.nvcsw-b.nvcsw, a.nivcsw-b.nivcsw};
}
void Push(const Event& event) {
  // Never block a measured thread or allocate in the allocator/recorder.
  // A mutex protects non-atomic payloads; an overwrite-style seqlock would
  // race with the consumer under C++'s memory model.
  std::unique_lock lock(event_mutex, std::try_to_lock);
  if (!lock || count == kCapacity) {
    dropped.fetch_add(1, std::memory_order_relaxed);
    return;
  }
  events[(head+count)%kCapacity] = event;
  ++count;
}
void Heartbeat() {
  uint64_t wake = 0;
  while (enabled.load(std::memory_order_acquire)) {
    const auto mark = Begin();
    std::this_thread::sleep_for(std::chrono::milliseconds(5));
    End(Kind::kHeartbeat, mark, ++wake);
  }
}
}  // namespace
Mark Begin(bool usage) {
  if (!enabled.load(std::memory_order_acquire)) return {};
  Mark mark;
  mark.tsc = Clock::QueryHostTickCount();
  if (usage) {
    const int who = usage_scope.load(std::memory_order_relaxed);
    if (who >= 0 && ReadUsage(who, mark.usage)) mark.who = int8_t(who);
    mark.cpu = sceKernelGetCurrentCpu();
  }
  return mark;
}
uint64_t End(Kind kind, const Mark& mark, uint64_t id, uint64_t aux) {
  if (!mark.tsc || !enabled.load(std::memory_order_acquire)) return 0;
  const auto now = Clock::QueryHostTickCount();
  if (now < mark.tsc) return 0;
  const auto duration = Us(now-mark.tsc);
  if (duration < kThresholdUs[size_t(kind)]) return duration;
  Event e;
  e.t0 = Us(mark.tsc-origin); e.duration = duration; e.id = id; e.aux = aux;
  e.kind = kind; e.tid = ps4_probe_threadid(); e.cpu0 = mark.cpu;
  e.cpu1 = sceKernelGetCurrentCpu();
  Usage after;
  if (mark.who >= 0 && ReadUsage(mark.who, after)) {
    e.who = mark.who; e.delta = Delta(after, mark.usage);
  }
  Push(e);
  return duration;
}
void Flush() {
  for (;;) {
    Event e;
    {
      std::lock_guard lock(event_mutex);
      if (!count) break;
      e = events[head]; head=(head+1)%kCapacity; --count;
    }
    REXLOG_WARN("ps4 probe {}: t0_us={} duration_us={} tid={} cpu={}->{} id={:X} aux={:X} "
                "usage={} user_us={} system_us={} minflt={} majflt={} vcsw={} ivcsw={}",
                kNames[size_t(e.kind)], e.t0, e.duration, e.tid, e.cpu0, e.cpu1, e.id, e.aux,
                e.who == RUSAGE_THREAD ? "thread" : e.who == RUSAGE_SELF ? "process" : "none",
                e.delta.utime_us, e.delta.stime_us, e.delta.minflt, e.delta.majflt,
                e.delta.nvcsw, e.delta.nivcsw);
  }
  const auto lost = dropped.exchange(0, std::memory_order_relaxed);
  if (lost) REXLOG_WARN("ps4 probe dropped: {}", lost);
}
void Start() {
  if (!REXCVAR_GET(ps4_stall_probe) || heartbeat.joinable()) return;
  freq = Clock::QueryHostTickFrequency(); origin = Clock::QueryHostTickCount();
  if (!freq) return;
  Usage before{}, after{};
  int who = -1;
  if (ReadUsage(RUSAGE_THREAD, before)) {
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
    if (ReadUsage(RUSAGE_THREAD, after)) {
      const auto d = Delta(after, before);
      // Reject a clock that reports wall time as CPU time.
      const auto cpu = d.utime_us + d.stime_us;
      if (cpu >= 0 && cpu < 10000) who = RUSAGE_THREAD;
    }
  }
  if (who < 0 && ReadUsage(RUSAGE_SELF, before)) who = RUSAGE_SELF;
  usage_scope.store(who, std::memory_order_relaxed);
  enabled.store(true, std::memory_order_release);
  try {
    heartbeat = std::thread(Heartbeat);
    REXLOG_WARN("ps4 probe enabled: tick-frequency={} origin={} heartbeat-ms=5 usage={} "
                "heartbeat-unpinned=true", freq, origin,
                who == RUSAGE_THREAD ? "thread" : who == RUSAGE_SELF ? "process" : "none");
  } catch (...) {
    enabled.store(false, std::memory_order_release);
    REXLOG_WARN("ps4 probe: unable to start heartbeat");
  }
}
void Stop() {
  if (!enabled.exchange(false, std::memory_order_acq_rel)) return;
  if (heartbeat.joinable()) heartbeat.join();
  Flush();
}
}  // namespace rex::ps4_probe
#endif
