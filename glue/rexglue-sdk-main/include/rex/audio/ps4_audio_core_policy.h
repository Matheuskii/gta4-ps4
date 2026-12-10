#pragma once
#include <cstdint>
namespace rex::audio {
 // Only select allowed CPUs. Never leave a callback with an empty mask.
 // The caller has checked that a reserved mixer CPU and another CPU exist.
 constexpr uint64_t CallbackOutsideMixer(uint64_t process_mask, uint64_t mixer_mask,
                                        uint64_t configured_callback_mask) noexcept {
   const auto allowed=process_mask & ~mixer_mask;
   const auto preferred=allowed & configured_callback_mask;
   return preferred ? preferred : allowed ? allowed : process_mask & configured_callback_mask;
 }
}
