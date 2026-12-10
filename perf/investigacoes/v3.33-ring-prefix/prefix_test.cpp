#include "native_ps4_ring_prefix.h"
#include <array>
#include <cassert>
#include <cstring>
#include <cstdint>
#include <random>
#include <iostream>
using rex::graphics::gta4_native::Ps4RingLargerPrefix;
struct Version { std::array<uint8_t,4096> bytes; };
struct Slot { const Version* version=nullptr; uint32_t kind=0, bytes=0, offset=0; };
int main() {
  std::mt19937 rng(12345);
  std::array<Version,16> versions{};
  for(auto& v:versions) for(auto& b:v.bytes)b=uint8_t(rng());
  std::array<Slot,2> slots{};
  std::array<uint8_t,4096*129> ring{};
  uint32_t cursor=64;
  uint64_t reused=0;
  for(unsigned n=0;n<200000;++n) {
    if(n%128==0){ slots={}; cursor=64; }
    unsigned kind=rng()%2;
    auto& last=slots[kind];
    const auto* v=(last.version && rng()%3!=0)?last.version:&versions[rng()%versions.size()];
    uint32_t bytes=256*(1+rng()%16);
    const bool hit=Ps4RingLargerPrefix(last.version,v,last.kind,kind,last.bytes,bytes,last.offset);
    uint32_t offset;
    if(hit){offset=last.offset;++reused;}
    else {offset=cursor;cursor+=bytes;assert(cursor<=ring.size());for(unsigned i=0;i<bytes;i+=4)for(unsigned j=0;j<4;++j)ring[offset+i+j]=v->bytes[i+3-j];last={v,kind,bytes,offset};}
    for(unsigned i=0;i<bytes;i+=4)for(unsigned j=0;j<4;++j)assert(ring[offset+i+j]==v->bytes[i+3-j]);
    assert(!Ps4RingLargerPrefix(v,v,kind,kind^1,4096,256,64));
    assert(!Ps4RingLargerPrefix(v,v,kind,kind,256,4096,64));
    assert(!Ps4RingLargerPrefix(v,v,kind,kind,4096,256,0));
    assert(!Ps4RingLargerPrefix(v,v,kind,kind,4096,0,64));
    assert(!Ps4RingLargerPrefix(nullptr,nullptr,kind,kind,4096,256,64));
  }
  assert(reused>0); std::cout<<"200000 uploads checked; "<<reused<<" synthetic prefix hits\n";
}
