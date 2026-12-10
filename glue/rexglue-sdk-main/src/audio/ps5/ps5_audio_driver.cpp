/**
 * [ps5 port] sceAudioOut audio driver (see ps5_audio_driver.h).
 */
#include <rex/audio/ps5/ps5_audio_driver.h>
#include <rex/frame_stats.h>
#if REX_PLATFORM_PS4
#include <rex/audio/ps4_cpu_window.h>
#include <rex/audio/ps4_audio_profile.h>
#include <rex/ps5_diag.h>
REXCVAR_DECLARE(bool, ps4_audio_reserve_mix_core);
#include <array>
#include <limits>
#endif

#include <algorithm>
#include <cstring>
#include <new>

#include <rex/assert.h>
#include <rex/audio/conversion.h>
#include <rex/audio/flags.h>
#include <rex/logging.h>

extern "C" {
int32_t sceAudioOutInit(void);
int32_t sceAudioOutOpen(int32_t user_id, int32_t type, int32_t index, uint32_t len, uint32_t freq,
                        uint32_t param);
int32_t sceAudioOutOutput(int32_t handle, const void* ptr);
int32_t sceAudioOutClose(int32_t handle);
}

REXCVAR_DECLARE(bool, audio_mute);
// [ps5 port] The sound queued ahead of the speakers: 12 frames is 64 ms. The
// generic 64 (341 ms) put every sound a third of a second behind the picture
// and the controller.
// The PS4 starts at 24 (128 ms): its game threads are held up for longer.
REXCVAR_DEFINE_UINT32(ps5_audio_frames, REX_PLATFORM_PS4 ? 24 : 12, "PS5",
                      "Sound frames queued ahead of the speakers (5.3 ms each): fewer is less delay")
    .range(2, 64);

#if REX_PLATFORM_PS4
#include <atomic>
namespace rex::ps5diag {
extern std::atomic<uint64_t> g_audio_gaps_total, g_audio_silent_frames_total;
}
#endif
namespace rex::audio {
extern std::atomic<uint64_t> g_mixer_callbacks, g_mixer_callback_us, g_mixer_callback_max_us;
}

namespace rex::audio::ps5 {

namespace {
// Frames the game handed over (SubmitFrame), for the 10 s line.
std::atomic<uint64_t> g_submitted_frames{0};
constexpr int32_t kSystemUser = 0xFF;
constexpr int32_t kPortTypeMain = 0;
constexpr uint32_t kFormatS16Stereo = 1;
}  // namespace

Ps5AudioDriver::Ps5AudioDriver(memory::Memory* memory, rex::thread::Semaphore* semaphore)
    : AudioDriver(memory), semaphore_(semaphore) {}

Ps5AudioDriver::~Ps5AudioDriver() { Shutdown(); }

bool Ps5AudioDriver::Initialize() {
  int32_t rc = sceAudioOutInit();
  // (Already initialized by someone else in the process is fine.)
  (void)rc;
  port_ = sceAudioOutOpen(kSystemUser, kPortTypeMain, 0, kChannelSamples, kFrequency,
                          kFormatS16Stereo);
  if (port_ < 0) {
    REXAPU_ERROR("PS5 audio: sceAudioOutOpen failed ({:#x})", uint32_t(port_));
    return false;
  }
#if REX_PLATFORM_PS4
  // (warnings on the PS4, so they show with log_level = "warn")
  REXAPU_WARN("PS5 audio: port {} (48000 Hz, 256-sample frames, s16 stereo)", port_);
#else
  REXAPU_INFO("PS5 audio: port {} (48000 Hz, 256-sample frames, s16 stereo)", port_);
#endif
#if REX_PLATFORM_PS4
  // Reserve the normal credits before gameplay: no per-block heap churn.
  frames_unused_.reserve(64);
  const auto reserve = std::clamp<uint32_t>(REXCVAR_GET(ps5_audio_frames), 2, 64);
  for (uint32_t i = 0; i < reserve; ++i) {
    auto* frame = new (std::nothrow) float[kFrameSamples];
    if (!frame) break;
    frames_unused_.push_back(frame);
  }
#endif
  running_ = true;
  thread_ = std::thread([this] { OutputThread(); });
  return true;
}

uint32_t Ps5AudioDriver::RecommendedInitialCredits(uint32_t configured_maximum) const {
  const uint32_t frames = std::clamp<uint32_t>(REXCVAR_GET(ps5_audio_frames), 2, std::max(2u, configured_maximum));
#if REX_PLATFORM_PS4
  REXAPU_WARN("PS5 audio: {} frames ahead of the speakers ({:.0f} ms)", frames,
              double(frames) * kChannelSamples * 1000.0 / kFrequency);
#else
  REXAPU_INFO("PS5 audio: {} frames ahead of the speakers ({:.0f} ms)", frames,
              double(frames) * kChannelSamples * 1000.0 / kFrequency);
#endif
  return frames;
}

void Ps5AudioDriver::SubmitFrame(uint32_t frame_ptr) {
#if REX_PLATFORM_PS4
  profile::Span measured(profile::kSubmit);
#endif
  const auto input_frame = memory_->TranslateVirtual<float*>(frame_ptr);
  float* frame = nullptr;
  {
    std::lock_guard<std::mutex> guard(frames_mutex_);
    if (!frames_unused_.empty()) {
#if REX_PLATFORM_PS4
      frame = frames_unused_.back();
      frames_unused_.pop_back();
#else
      frame = frames_unused_.top();
      frames_unused_.pop();
#endif
    }
  }
  // Even an unexpected pool miss must not hold the output thread's mutex.
  if (!frame) frame = new float[kFrameSamples];
  std::memcpy(frame, input_frame, kFrameSamples * sizeof(float));
  g_submitted_frames.fetch_add(1, std::memory_order_relaxed);
  {
    std::lock_guard<std::mutex> guard(frames_mutex_);
    frames_queued_.push(frame);
  }
#if REX_PLATFORM_PS4
  if (profile::Enabled()) profile::last_submit_ns.store(rex::frame_stats::NowNs(),std::memory_order_relaxed);
#endif
}

// sceAudioOutOutput blocks until the previous buffer has started playing, so
// this loop runs at exactly the output rate (one frame per 5.33 ms): a queued
// game frame when there is one (then the game may submit another: release
// the semaphore), else silence.
void Ps5AudioDriver::OutputThread() {
#if REX_PLATFORM_PS4
  const bool registered = REXCVAR_GET(ps4_audio_reserve_mix_core);
  if (registered) rex::ps5diag::RegisterThread("audio-out");
#endif
  alignas(16) int16_t pcm[kChannelSamples * 2];
  // Gaps: the game's sound not there in time (silence played instead), while
  // it isn't paused. Logged every 10 s there were any (a shorter queue,
  // ps5_audio_frames, leaves less room for the game's threads to be late).
  bool started = false, in_gap = false;
#if REX_PLATFORM_PS4
  // Keep the last emitted stereo sample for a 1 ms transition at underruns.
  int16_t last_sample[2] = {};
  bool last_audible = false;
  int64_t previous_tick = 0, max_tick_us = 0;
  int64_t window_start_ns = rex::frame_stats::NowNs();
  uint64_t max_tick_present = 0;
  uint32_t gap_run = 0, longest_gap = 0;
  size_t peak_queue = 0;
  const bool audio_profile = profile::Enabled();
  size_t min_queue = std::numeric_limits<size_t>::max();
  uint64_t queue_observations = 0, empty_observations = 0;
  struct Gap { int64_t tick, mix, callback, submit, present_ns; uint64_t present; uint32_t frame_us; };
  std::array<Gap,4> gap_records{};
  size_t gap_records_count=0;
#endif
  uint32_t gaps = 0, silent = 0, played = 0;
  while (running_) {
#if REX_PLATFORM_PS4
    const int64_t tick = rex::frame_stats::NowNs();
    if (previous_tick && (tick - previous_tick) / 1000 > max_tick_us) {
      max_tick_us = (tick - previous_tick) / 1000;
      max_tick_present = rex::frame_stats::g_presents.load(std::memory_order_relaxed);
    }
    previous_tick = tick;
#endif
    float* frame = nullptr;
    {
      std::lock_guard<std::mutex> guard(frames_mutex_);
      bool dequeue = !frames_queued_.empty();
#if REX_PLATFORM_PS4
      peak_queue = std::max(peak_queue, frames_queued_.size());
      if (audio_profile && started && !paused_.load(std::memory_order_relaxed)) {
        min_queue = std::min(min_queue,frames_queued_.size());
        ++queue_observations;
        if (!dequeue) ++empty_observations;
      }
#endif
      if (dequeue) {
        frame = frames_queued_.front();
        frames_queued_.pop();
      }
    }
    if (frame) {
      started = true, in_gap = false;
    } else if (started && !paused_.load(std::memory_order_relaxed)) {
      gaps += in_gap ? 0 : 1;
#if REX_PLATFORM_PS4
      if (!in_gap) rex::ps5diag::g_audio_gaps_total.fetch_add(1, std::memory_order_relaxed);
      if (audio_profile && !in_gap && gap_records_count<gap_records.size()) {
        gap_records[gap_records_count++]={tick,profile::last_mix_ns.load(std::memory_order_relaxed),
            profile::last_callback_ns.load(std::memory_order_relaxed),profile::last_submit_ns.load(std::memory_order_relaxed),
            rex::frame_stats::g_last_present_ns.load(std::memory_order_relaxed),
            rex::frame_stats::g_presents.load(std::memory_order_relaxed),rex::frame_stats::g_last_frame_us.load(std::memory_order_relaxed)};
      }
      rex::ps5diag::g_audio_silent_frames_total.fetch_add(1, std::memory_order_relaxed);
#endif
      in_gap = true;
      ++silent;
    }
#if REX_PLATFORM_PS4
    if (frame || paused_.load(std::memory_order_relaxed)) {
      gap_run = 0;
      if (!frame) in_gap = false;
    } else if (started) {
      longest_gap = std::max(longest_gap, ++gap_run);
    }
#endif
    if (++played == kFrequency * 10 / kChannelSamples) {
#if REX_PLATFORM_PS4
      // Drain clean intervals too so a later gap only reports its own window.
      const uint64_t submitted = g_submitted_frames.exchange(0, std::memory_order_relaxed);
      const uint64_t max_us = g_mixer_callback_max_us.exchange(0, std::memory_order_relaxed);
      const uint64_t callbacks = g_mixer_callbacks.exchange(0, std::memory_order_relaxed);
      const uint64_t callback_us = g_mixer_callback_us.exchange(0, std::memory_order_relaxed);
      const uint64_t sleeps = rex::frame_stats::g_guest_sleeps.exchange(0, std::memory_order_relaxed);
      const uint64_t asked = rex::frame_stats::g_guest_sleep_requested_us.exchange(0, std::memory_order_relaxed);
      const uint64_t took = rex::frame_stats::g_guest_sleep_actual_us.exchange(0, std::memory_order_relaxed);
      REXAPU_WARN("ps4 audio window: present={} gaps={} silent-blocks={} longest-gap-blocks={} "
                  "recovery-holds=0 queue-peak={} submitted={} mixer-max-us={} output-tick-max-us={} tick-present={} mix-cpu-us={} callback-cpu-us={} window-wall-us={}",
                  rex::frame_stats::g_presents.load(std::memory_order_relaxed), gaps, silent,
                  longest_gap, peak_queue, submitted, max_us, max_tick_us, max_tick_present,
                  ps4::mix_cpu_us.exchange(0, std::memory_order_relaxed),
                  ps4::callback_cpu_us.exchange(0, std::memory_order_relaxed),
                  (tick - window_start_ns) / 1000);
      if (audio_profile) {
        REXAPU_WARN("ps4 audio-queue: stamp-ns={} observations={} min-before-pop={} empty={} gap-records={} gap-omitted={}",
                    tick,queue_observations,queue_observations?min_queue:0,empty_observations,
                    gap_records_count,gaps>gap_records_count?gaps-gap_records_count:0);
        for (size_t i=0;i<gap_records_count;++i) {
          const auto& g=gap_records[i];
          REXAPU_WARN("ps4 audio-gap: tick-ns={} present={} last-mix-idle-ns={} last-callback-end-ns={} last-submit-ns={} last-present-ns={} last-frame-us={}",
                      g.tick,g.present,g.mix,g.callback,g.submit,g.present_ns,g.frame_us);
        }
        min_queue=std::numeric_limits<size_t>::max();
        queue_observations=empty_observations=gap_records_count=0;
      }
      window_start_ns = tick;
      longest_gap = 0;
      max_tick_us = 0;
      peak_queue = 0;
      if (silent) {
        REXAPU_WARN("PS5 audio: {} gaps in 10 s ({:.0f} ms of silence); {} frames ahead; {} frames "
                    "submitted, {} mixer callbacks averaging {:.2f} ms (max {:.1f} ms)",
                    gaps, double(silent) * kChannelSamples * 1000.0 / kFrequency,
                    REXCVAR_GET(ps5_audio_frames), submitted,
                    callbacks, callbacks ? double(callback_us) / 1000.0 / double(callbacks) : 0.0,
                    double(max_us) / 1000.0);
        REXAPU_WARN("PS4 guest sleeps: {} in 10 s, asked {:.2f} ms, took {:.2f} ms on average", sleeps,
                    sleeps ? double(asked) / 1000.0 / double(sleeps) : 0.0,
                    sleeps ? double(took) / 1000.0 / double(sleeps) : 0.0);
#else
      if (gaps) {
        REXAPU_INFO("PS5 audio: {} gaps in 10 s ({:.0f} ms of silence); {} frames ahead", gaps,
                    double(silent) * kChannelSamples * 1000.0 / kFrequency, REXCVAR_GET(ps5_audio_frames));
#endif
      }
      gaps = silent = played = 0;
    }
    const bool muted = REXCVAR_GET(audio_mute);
    const bool audible = frame && !muted;
    if (audible) {
      conversion::sequential_6_BE_to_interleaved_2_s16_LE(pcm, frame, kChannelSamples);
    } else {
      std::memset(pcm, 0, sizeof(pcm));
    }
#if REX_PLATFORM_PS4
    if (!muted && (audible != last_audible)) {
      constexpr int ramp = 48;
      for (int i = 0; i < ramp; ++i) {
        for (int ch = 0; ch < 2; ++ch) {
          pcm[2 * i + ch] = audible ? pcm[2 * i + ch] * (i + 1) / ramp
                                    : last_sample[ch] * (ramp - 1 - i) / ramp;
        }
      }
    }
    last_sample[0] = pcm[kChannelSamples * 2 - 2];
    last_sample[1] = pcm[kChannelSamples * 2 - 1];
    last_audible = audible;
#endif
    if (frame) {
      {
        std::lock_guard<std::mutex> guard(frames_mutex_);
#if REX_PLATFORM_PS4
        if (frames_unused_.size() < 64) {
          frames_unused_.push_back(frame);
          frame = nullptr;
        }
#else
        frames_unused_.push(frame);
        frame = nullptr;
#endif
      }
      delete[] frame;  // abnormal surplus, never while holding the mutex
      semaphore_->Release(1, nullptr);
    }
    {
#if REX_PLATFORM_PS4
      profile::Span measured(profile::kOutput);
#endif
      sceAudioOutOutput(port_, pcm);
    }
  }
#if REX_PLATFORM_PS4
  if (registered) rex::ps5diag::UnregisterThread();
#endif
}

void Ps5AudioDriver::Shutdown() {
  if (running_.exchange(false) && thread_.joinable()) {
    thread_.join();
  }
  if (port_ >= 0) {
    sceAudioOutOutput(port_, nullptr);  // (waits for the last buffer)
    sceAudioOutClose(port_);
    port_ = -1;
  }
  std::lock_guard<std::mutex> guard(frames_mutex_);
  while (!frames_unused_.empty()) {
#if REX_PLATFORM_PS4
    delete[] frames_unused_.back();
    frames_unused_.pop_back();
#else
    delete[] frames_unused_.top();
    frames_unused_.pop();
#endif
  }
  while (!frames_queued_.empty()) {
    delete[] frames_queued_.front();
    frames_queued_.pop();
  }
}

}  // namespace rex::audio::ps5
