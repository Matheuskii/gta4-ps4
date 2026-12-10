#pragma once
#include <bit>
#include <cstdint>
namespace rex::audio {
template<class F> inline void ForXmaBits(uint32_t mask,F&& visit){
 while(mask){
  const unsigned bit=std::countr_zero(mask);
  mask &= mask-1;
  visit(bit);
 }
}
} // namespace rex::audio
