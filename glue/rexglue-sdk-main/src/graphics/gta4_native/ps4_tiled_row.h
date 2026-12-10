// Uses the existing Xenos address function for each 32x32 tile base. At 8 bytes
// per block the intra-tile offsets repeat, with adjacent pairs 16 bytes wide.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <tmmintrin.h>
#include <rex/graphics/pipeline/texture/util.h>

namespace rex::graphics::texture_conversion {
[[gnu::target("ssse3")]] inline bool CopyTiled8ByteRow(
    uint8_t* dst, const uint8_t* layer, uint32_t x, uint32_t y,
    uint32_t pitch, uint32_t width, xenos::Endian endian) {
  static const auto offsets = [] {
    std::array<std::array<uint16_t, 16>, 32> out{};
    for (unsigned row = 0; row < 32; ++row)
      for (unsigned pair = 0; pair < 16; ++pair)
        out[row][pair] = uint16_t(texture_util::GetTiledOffset2D(pair * 2, row, 32, 3));
    return out;
  }();
  const auto& row = offsets[y & 31];
  const int lane_xor = endian == xenos::Endian::k8in16 ? 1 :
                       endian == xenos::Endian::k8in32 ? 3 :
                       endian == xenos::Endian::k16in32 ? 2 : 0;
  const auto mask = _mm_xor_si128(_mm_setr_epi8(0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15),
                                  _mm_set1_epi8(char(lane_xor)));
  if (!width) return true;
  // A macro tile is 32 x 32 blocks of eight bytes. Get the first tile
  // from Xenos addressing and advance whole tiles without redoing the swizzle.
  int64_t base = texture_util::GetTiledOffset2D(x & ~31u, y & ~31u, pitch, 3);
  // A fixed trip count lets the compiler unroll full tiles. Most of the
  // bytes in a large texture take this path.
  if (((x | width) & 31u) == 0) {
    for (uint32_t i = 0; i < width; i += 32, base += 8192) {
      if (base < 0 || base > INT32_MAX - 8191) return false;
      for (unsigned pair = 0; pair < 16; ++pair) {
        const auto bytes = _mm_loadu_si128(
            reinterpret_cast<const __m128i*>(layer + base + row[pair]));
        _mm_storeu_si128(reinterpret_cast<__m128i*>(dst + size_t(i) * 8 + pair * 16),
                         _mm_shuffle_epi8(bytes, mask));
      }
    }
    return true;
  }
  unsigned first = x & 31u;
  while (width) {
    if (base < 0 || base > INT32_MAX - 8191) return false;
    const uint8_t* tile = layer + base;
    const unsigned count = std::min(width, 32u - first);
    const unsigned end = first + count;
    unsigned lane = first;
    if (lane & 1u) {
      const auto bytes = _mm_loadl_epi64(reinterpret_cast<const __m128i*>(tile + row[lane / 2] + 8));
      _mm_storel_epi64(reinterpret_cast<__m128i*>(dst), _mm_shuffle_epi8(bytes, mask));
      ++lane;
      dst += 8;
    }
    for (; lane + 1 < end; lane += 2) {
      const auto bytes = _mm_loadu_si128(reinterpret_cast<const __m128i*>(tile + row[lane / 2]));
      _mm_storeu_si128(reinterpret_cast<__m128i*>(dst), _mm_shuffle_epi8(bytes, mask));
      dst += 16;
    }
    if (lane < end) {
      const auto bytes = _mm_loadl_epi64(reinterpret_cast<const __m128i*>(tile + row[lane / 2]));
      _mm_storel_epi64(reinterpret_cast<__m128i*>(dst), _mm_shuffle_epi8(bytes, mask));
      dst += 8;
    }
    width -= count;
    first = 0;
    base += 8192;
  }
  return true;
}
}  // namespace rex::graphics::texture_conversion

