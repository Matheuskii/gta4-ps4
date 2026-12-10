#include <catch2/catch_test_macros.hpp>

#include <random>
#include <vector>

#include <rex/graphics/pipeline/texture/conversion.h>
#include <rex/graphics/pipeline/texture/util.h>

namespace {
using namespace rex::graphics;
using xenos::Endian;

TEST_CASE("texture rows select guest byte lanes even inside partial swap words", "[gta4-native][texture]") {
  std::vector<uint8_t> layer(128 * 64 * 8 * 16);
  std::mt19937 random(37);
  for (auto& byte : layer) byte = uint8_t(random());

  for (uint32_t log2 = 0; log2 <= 4; ++log2) {
    const uint32_t bytes = 1u << log2;
    for (auto endian : {Endian::kNone, Endian::k8in16, Endian::k8in32, Endian::k16in32}) {
      for (int layout = 0; layout < 3; ++layout) {
        for (uint32_t x : {0u, 1u, 6u, 17u, 31u}) {
          for (uint32_t y : {0u, 1u, 8u, 17u, 33u}) {
            for (uint32_t z : {0u, 3u, 5u}) {
              const auto offset = [&](uint32_t sx) -> int32_t {
                if (layout == 1) return texture_util::GetTiledOffset2D(sx, y, 128, log2);
                if (layout == 2) return texture_util::GetTiledOffset3D(sx, y, z, 128, 64, log2);
                return ((z * 64 + y) * 128 + sx) * bytes;
              };
              // Xenos swaps lanes inside a guest word. Individual 8- and
              // 16-bit texels can occupy just part of that word.
              const uint32_t lane = endian == Endian::k8in16 ? 1u :
                                    endian == Endian::k8in32 ? 3u :
                                    endian == Endian::k16in32 ? 2u : 0u;
              for (uint32_t width : {1u, 2u, 3u, 4u, 17u, 37u}) {
                constexpr size_t guard = 16;
                std::vector<uint8_t> expected(guard + width * bytes + guard, 0x5a);
                auto actual = expected;
                for (uint32_t i = 0; i < width; ++i) {
                  const auto address = offset(x + i);
                  for (uint32_t byte = 0; byte < bytes; ++byte) {
                    expected[guard + i * bytes + byte] = layer[(address + byte) ^ lane];
                  }
                }
                REQUIRE(texture_conversion::CopySwapBlockRow(endian, actual.data() + guard,
                            layer.data(), x, width, bytes, layout != 0, offset));
                REQUIRE(actual == expected);
              }
            }
          }
        }
      }
    }
  }
}

TEST_CASE("batched texture rows reject invalid offsets before copying the run",
          "[gta4-native][texture]") {
  uint8_t byte = 0;
  for (int32_t offset : {-1, INT32_MAX - 1}) {
    REQUIRE_FALSE(texture_conversion::CopySwapBlockRow(Endian::kNone, &byte, &byte, 0, 4, 2,
                                                       false, [=](uint32_t) { return offset; }));
  }
}
}  // namespace

#if defined(__x86_64__) && (defined(__clang__) || defined(__GNUC__))
#include "../../../src/graphics/gta4_native/ps4_tiled_row.h"

TEST_CASE("PS4 8-byte tiled rows match Xenos addresses at packed mip edges",
          "[gta4-native][texture][ps4]") {
  using namespace rex::graphics;
  if (!__builtin_cpu_supports("ssse3")) SKIP("requires SSSE3");
  std::mt19937 random(39);
  std::vector<uint8_t> source(384 * 96 * 8);
  for (auto& byte : source) byte = uint8_t(random());
  for (unsigned pitch : {32u, 95u, 160u, 320u}) {
    for (unsigned y : {0u, 1u, 8u, 17u, 31u, 32u, 63u, 70u}) {
      for (unsigned x = 0; x < 64 && x < pitch; ++x) {
        for (unsigned width : {0u, 1u, 2u, 3u, 8u, 16u, 31u, 32u, 33u, 65u, 256u, 320u}) {
          if (x + width > pitch) continue;
          for (auto endian : {Endian::kNone, Endian::k8in16, Endian::k8in32, Endian::k16in32}) {
            const unsigned swap = endian == Endian::k8in16 ? 1 : endian == Endian::k8in32 ? 3 :
                                  endian == Endian::k16in32 ? 2 : 0;
            // Unaligned destination with untouched bytes on both ends.
            std::vector<uint8_t> expected(11 + width * 8 + 17, 0x5a);
            auto actual = expected;
            for (unsigned i = 0; i < width; ++i) {
              const int32_t offset = texture_util::GetTiledOffset2D(x + i, y, pitch, 3);
              for (unsigned byte = 0; byte < 8; ++byte)
                expected[11 + i * 8 + byte] = source[offset + (byte ^ swap)];
            }
            REQUIRE(texture_conversion::CopyTiled8ByteRow(actual.data() + 11, source.data(),
                                                           x, y, pitch, width, endian));
            REQUIRE(actual == expected);
          }
        }
      }
    }
  }
}
#endif
