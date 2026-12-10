#pragma once
#include <cstddef>
#include <cstdint>
#if defined(__SSSE3__)
#include <tmmintrin.h>
#endif
namespace rex::graphics::gta4_native {
// Return the number of bytes transformed; caller retains the scalar tail.
// Partial overlap keeps the original forward scalar semantics.
inline size_t NativeSwapGuestVectorPrefix(uint8_t* dst, const uint8_t* src,
                                          size_t size, bool words32,
                                          uint32_t allowed32 = UINT32_MAX) {
#if defined(__SSSE3__)
  const auto a = reinterpret_cast<uintptr_t>(dst);
  const auto b = reinterpret_cast<uintptr_t>(src);
  if (a != b && (a > b ? a-b : b-a) < size) return 0;
  const __m128i order = words32
    ? _mm_setr_epi8(3,2,1,0,7,6,5,4,11,10,9,8,15,14,13,12)
    : _mm_setr_epi8(1,0,3,2,5,4,7,6,9,8,11,10,13,12,15,14);
  const __m128i mask = _mm_set1_epi32(static_cast<int32_t>(allowed32));
  size_t i = 0;
  for (; size-i>=16; i+=16) {
    const auto value = _mm_shuffle_epi8(
       _mm_loadu_si128(reinterpret_cast<const __m128i*>(src+i)),order);
    // Stop BEFORE a block containing a masked index so the old scalar
    // path emits exactly the original diagnostic records.
    if (words32 && allowed32 != UINT32_MAX &&
        _mm_movemask_epi8(_mm_cmpeq_epi8(_mm_andnot_si128(mask,value),
                                        _mm_setzero_si128())) != 0xffff) break;
    _mm_storeu_si128(reinterpret_cast<__m128i*>(dst+i),value);
  }
  return i;
#else
  (void)dst;(void)src;(void)size;(void)words32;(void)allowed32;
  return 0;
#endif
}
}
