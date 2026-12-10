#pragma once
#include <cstdint>

namespace rex::graphics::gta4_native {
// Caller owns both versions, has validated requested materialized bytes and
// reset last on the current ring segment boundary. Same kind and version
// are mandatory: neither a hash nor a recycled address is sufficient.
inline constexpr bool Ps4RingLargerPrefix(const void* stored_version,
                                          const void* requested_version,
                                          uint32_t stored_kind, uint32_t requested_kind,
                                          uint32_t stored_bytes, uint32_t requested_bytes,
                                          uint32_t stored_offset) noexcept {
  return stored_version && stored_version == requested_version &&
         stored_kind == requested_kind && stored_offset && requested_bytes &&
         stored_bytes > requested_bytes;
}
}  // namespace rex::graphics::gta4_native
