#pragma once
#include <array>
#include <cstdint>
#include <cstddef>
#include <memory>
#include <cstring>
namespace rex::graphics::gta4_native {
template<class Key, class Version, size_t N=512>
class NativePermanentConstantCache {
  static_assert(N && !(N&(N-1)));
  struct Entry { Key key{}; std::shared_ptr<const Version> source; uint32_t serial=0, offset=0; };
  std::array<Entry,N> entries_{};
 public:
  struct Result { uint32_t offset=0; bool promote=false; };
  Result Find(const Key& key, const std::shared_ptr<const Version>& v, uint32_t serial) {
    auto& e=entries_[size_t((key.hash^(uint64_t(key.bytes)<<32)^key.kind)*0x9E3779B97F4A7C15ull)&(N-1)];
    if (e.source && e.key==key) {
      const auto& a=e.source->materialized;
      const auto& b=v->materialized;
      if (e.source==v || (a && b && a->size()>=key.bytes && b->size()>=key.bytes &&
          (!e.source->materialized_bytes || e.source->materialized_bytes>=key.bytes) &&
          (!v->materialized_bytes || v->materialized_bytes>=key.bytes) &&
          std::memcmp(a->data(),b->data(),key.bytes)==0)) {
        if(e.offset)return {e.offset,false};
        return {0,e.serial!=serial};
      }
    }
    // Never replace an admitted entry: its immutable GPU storage may be in flight.
    if(!e.offset)e={key,v,serial,0};
    return {};
  }
  bool Admit(const Key& key, uint32_t offset) {
    auto& e=entries_[size_t((key.hash^(uint64_t(key.bytes)<<32)^key.kind)*0x9E3779B97F4A7C15ull)&(N-1)];
    if(!offset || !e.source || !(e.key==key) || e.offset)return false;
    e.offset=offset;return true;
  }
  void Reset(){entries_={};}
};
}
