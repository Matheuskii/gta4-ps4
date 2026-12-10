#pragma once
#include <rex/audio/ps4_audio_profile_core.h>
#include <rex/cvar.h>
#include <rex/frame_stats.h>
#include <rex/ps4_thread_cpu.h>
#include <pthread.h>
REXCVAR_DECLARE(bool, ps4_audio_profile);
namespace rex::audio::profile {
enum Stage : unsigned {
  kMixCycle, kMixIdle, kCallback, kGuestWait, kBarrier, kKick, kWork,
  kPrepare, kPacket, kConvert, kReset, kPoolOpen, kPoolFree, kWorkerWait,
  kSubmit, kOutput, kStageCount
};
enum Role : unsigned { kMix, kCallbackThread, kMain, kRender, kXmaWorker, kPool, kSink, kOther, kRoleCount };
inline constexpr const char* stage_names[] = {
  "mix-cycle","mix-idle","callback","guest-wait","barrier-82191360","xma-kick",
  "xma-work","xma-prepare","xma-codec","xma-convert","xma-reset",
  "pool-open","pool-free","xma-worker-wait","submit","output-call"
};
inline constexpr const char* role_names[] = {"mix","callback","main","render","xma-worker","pool","sink","other"};
inline constexpr unsigned divisors[] = {4,4,4,8,8,16,16,16,16,16,16,8,8,8,8,8};
static_assert(sizeof(divisors)/sizeof(*divisors)==kStageCount);
inline Cell cells[kStageCount][kRoleCount];
inline thread_local bool is_xma_worker=false;
inline std::atomic<uint32_t> mix_tid{0}, callback_tid{0}, xma_tid{0};
inline std::atomic<int64_t> last_mix_ns{0}, last_callback_ns{0}, last_submit_ns{0};
inline bool Enabled() { return REXCVAR_GET(ps4_audio_profile); }
inline Role CurrentRole(Stage stage) {
  if (stage==kPoolOpen || stage==kPoolFree) return kPool;
  if (stage==kOutput) return kSink;
  if (is_xma_worker) return kXmaWorker;
  const auto self=reinterpret_cast<uintptr_t>(pthread_self());
  if (self==frame_stats::g_audio_mix_thread.load(std::memory_order_relaxed)) return kMix;
  if (self==frame_stats::g_audio_worker_thread.load(std::memory_order_relaxed)) return kCallbackThread;
  if (self==frame_stats::g_game_main_thread.load(std::memory_order_relaxed)) return kMain;
  if (self==frame_stats::g_title_thread.load(std::memory_order_relaxed)) return kRender;
  return kOther;
}
struct Mark { int64_t wall_ns=0, cpu_us=-1; Stage stage=kMixCycle; Role role=kOther; };
inline Mark Begin(Stage stage) {
  if (!Enabled()) return {};
  static thread_local uint32_t states[kStageCount]{};
  if (!Select(states[stage],divisors[stage])) return {};
  const auto role=CurrentRole(stage);
  const auto wall=frame_stats::NowNs();
  return {wall,rex::ps4_diag::ThreadCpuMicros(),stage,role};
}
inline void End(Mark mark) {
  if (!mark.wall_ns) return;
  const auto cpu=rex::ps4_diag::ThreadCpuMicros();
  const auto wall=frame_stats::NowNs();
  if (wall<mark.wall_ns) return;
  cells[mark.stage][mark.role].Record(uint64_t(wall-mark.wall_ns)/1000,
      mark.cpu_us>=0 && cpu>=mark.cpu_us ? cpu-mark.cpu_us : -1);
}
class Span {
 public:
  explicit Span(Stage stage): mark_(Begin(stage)) {}
  ~Span(){ End(mark_); }
  Span(const Span&)=delete;
  Span& operator=(const Span&)=delete;
 private: Mark mark_;
};
inline thread_local Mark mix_cycle{};
inline void EnterMixIdle(int64_t now) {
  if (!Enabled()) return;
  End(mix_cycle); mix_cycle={};
  last_mix_ns.store(now,std::memory_order_relaxed);
}
inline void LeaveMixIdle() { if (Enabled()) mix_cycle=Begin(kMixCycle); }
} // namespace rex::audio::profile
