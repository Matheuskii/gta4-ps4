#pragma once
#include <cstdint>
#include <limits>

namespace rex::graphics::gta4_native {
// Ring bindings are valid only for this frame, and temporal replay requires
// the arena banks. Use the same condition for assembly, planning and binding.
constexpr bool Ps4RingBanksAvailable(uint32_t vertex, uint32_t pixel,
    uint32_t serial, uint32_t expected, bool ready, bool temporal) {
  return ready && !temporal && vertex && pixel && serial && serial == expected;
}
// Same version + prefix tag used by NativeImmutableBindings. Two shaders
// reading different prefixes of a version may require separate full banks.
constexpr uint64_t Ps4ConstantVersionKey(uint64_t identity, uint32_t bank,
    uint32_t prefix) {
  return identity | (prefix < bank ? (uint64_t(prefix / 16 + 1) << 48) : 0);
}
constexpr uint64_t Ps4ConstantGrowth(uint64_t required, uint64_t limit,
    uint64_t granularity) {
  if (!required || required > limit || !granularity ||
      (granularity & (granularity - 1))) return 0;
  const auto mask = granularity - 1;
  if (required > std::numeric_limits<uint64_t>::max() - mask) return required;
  const auto rounded = (required + mask) & ~mask;
  return rounded <= limit ? rounded : limit;
}
constexpr uint64_t Ps4BoundAdd(uint64_t bound, uint64_t bytes) {
  return bytes > std::numeric_limits<uint64_t>::max() - bound
      ? std::numeric_limits<uint64_t>::max() : bound + bytes;
}
constexpr bool Ps4MemoryPressure(bool previous, uint64_t largest_extent) {
  return previous ? largest_extent < (256ull << 20) : largest_extent < (128ull << 20);
}
}  // namespace rex::graphics::gta4_native
