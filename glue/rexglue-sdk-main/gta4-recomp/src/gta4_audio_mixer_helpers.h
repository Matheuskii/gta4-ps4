#pragma once

#include <atomic>
#include <cstdint>
#include <map>
#include <mutex>
#include <utility>

namespace rex::gta4 {

class MixerGroupBarrier {
 public:
  template <typename StoreArrival, typename ClearSlot, typename Pause>
  bool Join(uint32_t slot_address, uint64_t expected_mask, uint32_t thread_index,
            StoreArrival&& store_arrival, ClearSlot&& clear_slot, Pause&& pause) {
    if (thread_index >= 8) return false;
    const uint64_t arrival_bit = uint64_t{1} << (56 - thread_index * 8);
    if (!(expected_mask & arrival_bit)) return false;

    State* state;
    uint64_t generation;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      state = &states_[{slot_address, expected_mask}];
      generation = state->generation.load(std::memory_order_relaxed);
      store_arrival();
      state->arrived_mask |= arrival_bit;
      if (state->arrived_mask == expected_mask) {
        clear_slot();
        state->arrived_mask = 0;
        state->generation.fetch_add(1, std::memory_order_release);
        return true;
      }
    }

    while (state->generation.load(std::memory_order_acquire) == generation) {
      pause();
    }
    return true;
  }

 private:
  struct State {
    uint64_t arrived_mask = 0;
    std::atomic<uint64_t> generation{0};
  };

  std::mutex mutex_;
  std::map<std::pair<uint32_t, uint64_t>, State> states_;
};

}  // namespace rex::gta4
