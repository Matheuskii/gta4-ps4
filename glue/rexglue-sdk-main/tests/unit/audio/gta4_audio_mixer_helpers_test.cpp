#include <atomic>
#include <cstdint>
#include <thread>
#include <vector>

#include <catch2/catch_test_macros.hpp>

#include "gta4_audio_mixer_helpers.h"

namespace {

void RunMixerGroupBarrierStressTest(uint32_t participant_count) {
  constexpr uint32_t kRounds = 150'000;
  constexpr uint32_t kSlotAddress = 0x1000;
  rex::gta4::MixerGroupBarrier barrier;
  std::atomic<uint64_t> slot{0};
  std::atomic<uint32_t> clear_count{0};
  std::atomic<uint32_t> failed_joins{0};
  uint64_t expected_mask = 0;
  for (uint32_t index = 0; index < participant_count; ++index) {
    expected_mask |= uint64_t{1} << (56 - index * 8);
  }

  std::vector<std::thread> participants;
  participants.reserve(participant_count);
  for (uint32_t index = 0; index < participant_count; ++index) {
    participants.emplace_back([&, index] {
      const uint64_t arrival_bit = uint64_t{1} << (56 - index * 8);
      for (uint32_t round = 0; round < kRounds; ++round) {
        const bool joined = barrier.Join(
            kSlotAddress, expected_mask, index,
            [&] { slot.fetch_or(arrival_bit, std::memory_order_relaxed); },
            [&] {
              slot.store(0, std::memory_order_relaxed);
              clear_count.fetch_add(1, std::memory_order_relaxed);
            },
            [] { std::this_thread::yield(); });
        if (!joined) failed_joins.fetch_add(1, std::memory_order_relaxed);
      }
    });
  }
  for (std::thread& participant : participants) participant.join();

  CHECK(failed_joins.load(std::memory_order_relaxed) == 0);
  CHECK(clear_count.load(std::memory_order_relaxed) == kRounds);
  CHECK(slot.load(std::memory_order_relaxed) == 0);
}

}  // namespace

TEST_CASE("GTA IV mixer group barrier serializes final arrivals") {
  SECTION("two participants") { RunMixerGroupBarrierStressTest(2); }
  SECTION("three participants") { RunMixerGroupBarrierStressTest(3); }
}
