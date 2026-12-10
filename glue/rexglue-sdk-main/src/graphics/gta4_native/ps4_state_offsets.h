#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>

namespace rex::graphics::gta4_native {
// Within one unpublished batch, a later value can replace an earlier one
// for the same device and field. Changing device starts a new sequence.
template <size_t N>
class Ps4StateOffsets {
 public:
  static constexpr size_t missing = std::numeric_limits<size_t>::max();
  size_t ReplaceAt(uint32_t device, size_t key, size_t append_offset) {
    if (!append_offset || device != device_) {
      device_ = device;
      if (!++batch_) {
        stamps_.fill(0);
        batch_ = 1;
      }
    }
    if (stamps_[key] == batch_) return offsets_[key];
    stamps_[key] = batch_;
    offsets_[key] = append_offset;
    return missing;
  }
 private:
  std::array<uint32_t, N> stamps_{};
  std::array<size_t, N> offsets_{};
  uint32_t device_ = 0, batch_ = 0;
};
}  // namespace rex::graphics::gta4_native
