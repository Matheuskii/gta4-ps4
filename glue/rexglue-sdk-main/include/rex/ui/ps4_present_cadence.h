#pragma once
#include <array>
#include <algorithm>
#include <cstdint>
namespace rex::ui {
struct Ps4Cadence {
  // Queue receipts only, not physical scanout. Only successful real guest passes.
  uint64_t begin=0,last_unique_ns=0,last_serial=0;
  uint64_t unique=0,repeat=0,missing=0,discontinuities=0,other=0;
  uint64_t interval_sum_us=0,interval_count=0,maximum_us=0;
  std::array<uint64_t,251> hist{}; // 1ms buckets, 250ms overflow.
  void Note(uint64_t now,uint64_t serial,bool real) {
    if (!begin) begin=now;
    if (!real || !serial) {++other;last_serial=last_unique_ns=0;return;}
    if (serial==last_serial) {++repeat;return;}
    ++unique;
    if(last_serial && serial>last_serial && now>=last_unique_ns) {
      missing+=serial-last_serial-1;
      const auto us=(now-last_unique_ns)/1000;
      interval_sum_us+=us;++interval_count;maximum_us=std::max(maximum_us,us);
      ++hist[std::min<uint64_t>(250,us/1000)];
    } else if(last_serial) ++discontinuities;
    last_serial=serial;last_unique_ns=now;
  }
  uint64_t Quantile(unsigned pct) const {
    if(!interval_count)return 0;
    const auto n=(interval_count*pct+99)/100;
    uint64_t count=0;
    for(unsigned i=0;i<hist.size();++i){count+=hist[i];if(count>=n)return i;}
    return 250;
  }
  bool Ready(uint64_t now) const {return begin && now>=begin && now-begin>=10000000000ull;}
  void ResetWindow(uint64_t now) {
    const auto s=last_serial,t=last_unique_ns;
    *this={};begin=now;last_serial=s;last_unique_ns=t;
  }
};
}
