#pragma once
// Fixed 276-sample abs window, width 21. Call only with non-NaN,
// nonnegative IEEE754 values and DAZ disabled (guest original FP mode).
#include <bit>
#include <cstdint>
#include <immintrin.h>
#include <algorithm>
namespace rex::audio::peak {
inline void PrefixSuffix21(const float* in, float* prefix, float* suffix) noexcept {
  constexpr unsigned n=276,w=21;
  for(unsigned start=0;start<n;start+=w){
    const unsigned end=std::min(start+w,n);
    unsigned i=start;
    __m128i carry=_mm_setzero_si128();
    for(;i+4<=end;i+=4){
      auto v=_mm_loadu_si128(reinterpret_cast<const __m128i*>(in+i));
      v=_mm_max_epu32(v,_mm_slli_si128(v,4));
      v=_mm_max_epu32(v,_mm_slli_si128(v,8));
      v=_mm_max_epu32(v,carry);
      _mm_storeu_si128(reinterpret_cast<__m128i*>(prefix+i),v);
      carry=_mm_shuffle_epi32(v,0xff);
    }
    uint32_t c=uint32_t(_mm_cvtsi128_si32(carry));
    for(;i<end;++i){c=std::max(c,std::bit_cast<uint32_t>(in[i]));prefix[i]=std::bit_cast<float>(c);}
    i=end;carry=_mm_setzero_si128();
    for(;i>=start+4;){
      i-=4;
      auto v=_mm_loadu_si128(reinterpret_cast<const __m128i*>(in+i));
      v=_mm_max_epu32(v,_mm_srli_si128(v,4));
      v=_mm_max_epu32(v,_mm_srli_si128(v,8));
      v=_mm_max_epu32(v,carry);
      _mm_storeu_si128(reinterpret_cast<__m128i*>(suffix+i),v);
      carry=_mm_shuffle_epi32(v,0x00);
    }
    c=uint32_t(_mm_cvtsi128_si32(carry));
    while(i>start){--i;c=std::max(c,std::bit_cast<uint32_t>(in[i]));suffix[i]=std::bit_cast<float>(c);}
  }
}
} // namespace rex::audio::peak
