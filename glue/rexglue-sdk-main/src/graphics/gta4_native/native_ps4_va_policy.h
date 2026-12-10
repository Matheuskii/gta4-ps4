#pragma once
#include <cstdint>
#include <cstddef>
namespace rex::graphics::gta4_native {
// ABI of the pinned Orbis ac_drm_query_heap_info; all values include VA
// reservations (including guard pages), NOT physical memory consumption.
struct Ps4VaHeapInfo {
  uint64_t capacity = 0, occupied = 0, largest = 0;
  constexpr bool valid() const {
    return capacity && occupied <= capacity && largest <= capacity - occupied;
  }
  constexpr uint64_t free() const { return valid() ? capacity - occupied : 0; }
};
static_assert(sizeof(Ps4VaHeapInfo) == 24);
constexpr bool Ps4VaPressure(Ps4VaHeapInfo va, bool previous) {
  if (!va.valid()) return previous;
  // Hysteresis: retain room for large persistent/upload buffers, not just
  // the 704 KiB texture allocation that failed in the reference session.
  const uint64_t mib = 1ull << 20;
  return previous ? (va.free() < 256*mib || va.largest < 96*mib)
                  : (va.free() < 160*mib || va.largest < 48*mib);
}
constexpr uint32_t Ps4VaRetention(Ps4VaHeapInfo va, bool pressure) {
  if (!pressure || !va.valid()) return 600;
  return va.free() < (64ull << 20) || va.largest < (16ull << 20) ? 90 : 180;
}
constexpr size_t Ps4VaScanBudget(bool pressure) { return pressure ? 256 : 128; }
constexpr size_t Ps4VaEvictionBudget(bool pressure) { return pressure ? 32 : 64; }
} // namespace rex::graphics::gta4_native
