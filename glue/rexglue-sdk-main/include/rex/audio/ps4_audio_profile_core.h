#pragma once
// Bounded diagnostic aggregation: no wait, heap, or I/O on producers.
#include <atomic>
#include <cstdint>
#include <algorithm>
namespace rex::audio::profile {
struct Totals {
  uint64_t samples=0, valid_cpu=0, wall_us=0, valid_wall_us=0, cpu_us=0;
  uint64_t max_wall_us=0, max_cpu_us=0, dropped=0;
};
class Cell {
 public:
  void Record(uint64_t wall, int64_t cpu) {
    if (busy_.test_and_set(std::memory_order_acquire)) {
      dropped_.fetch_add(1,std::memory_order_relaxed); return;
    }
    ++value_.samples;
    value_.wall_us += wall;
    value_.max_wall_us = std::max(value_.max_wall_us,wall);
    // CPU sampled inside the wall interval; allow one microsecond of rounding.
    if (cpu >= 0 && uint64_t(cpu) <= wall+1) {
      ++value_.valid_cpu;
      value_.valid_wall_us += wall;
      value_.cpu_us += uint64_t(cpu);
      value_.max_cpu_us = std::max(value_.max_cpu_us,uint64_t(cpu));
    }
    busy_.clear(std::memory_order_release);
  }
  bool Drain(Totals& out) {
    if (busy_.test_and_set(std::memory_order_acquire)) return false;
    out=value_; value_={};
    out.dropped=dropped_.exchange(0,std::memory_order_relaxed);
    busy_.clear(std::memory_order_release); return true;
  }
 private:
  std::atomic_flag busy_{};
  std::atomic<uint64_t> dropped_{0};
  Totals value_{};
};
// Independent per-thread/per-stage state; avoids systematic every-N aliasing.
inline bool Select(uint32_t& state, uint32_t divisor) {
  if (!state) state=0xA341316Cu;
  state ^= state<<13; state ^= state>>17; state ^= state<<5;
  return (state & (divisor-1)) == 0;
}
} // namespace rex::audio::profile
