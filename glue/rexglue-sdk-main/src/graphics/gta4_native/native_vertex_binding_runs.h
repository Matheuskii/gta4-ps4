#pragma once
#include <bit>
#include <cstdint>
namespace rex::graphics::gta4_native {
// Only consecutive changed bindings may be emitted in a single Vulkan call.
// Never bridge an unbound/unchanged gap with an uninitialized buffer.
template<class Emit> inline void NativeVertexBindingRuns(uint32_t mask, Emit emit) {
  while (mask) {
    const unsigned first = std::countr_zero(mask);
    const unsigned count = std::countr_one(mask >> first);
    emit(first, count);
    if (count == 32) break;
    mask &= ~(((uint32_t{1} << count) - 1) << first);
  }
}
}
