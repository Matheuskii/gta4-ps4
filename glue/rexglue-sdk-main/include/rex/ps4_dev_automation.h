#pragma once
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <algorithm>
#include <cmath>

namespace rex::ps4dev {
// Only the reviewed title input poll publishes these observations. No guest
// pointers are read by the diagnostic thread. Unknown is deliberately distinct.
enum class Scene : uint8_t { Unknown, Frontend, Candidate };
inline std::atomic<uint8_t> scene{0};
inline std::atomic<uint64_t> scene_epoch{0};
inline void Publish(bool frontend, bool ped, bool blocked) {
  scene.store(uint8_t(frontend ? Scene::Frontend : ped && !blocked ? Scene::Candidate : Scene::Unknown), std::memory_order_relaxed);
  scene_epoch.fetch_add(1, std::memory_order_release);
}
// Coordinates are copied from the already validated guest-side Sony snapshot,
// never from the diagnostic thread. One writer at a time; reader skips races.
struct RoutePoint {float x=0,y=0,z=0; uint32_t flags=0; uint64_t tick_ms=0;};
inline std::atomic_flag route_writer=ATOMIC_FLAG_INIT;
inline std::atomic<uint64_t> route_seq{0}, route_tick{0};
inline std::atomic<float> route_x{0},route_y{0},route_z{0};
inline std::atomic<uint32_t> route_flags{0};
inline void PublishRoute(uint64_t tick, bool valid, float x, float y, float z,
                         bool vehicle, unsigned wanted, unsigned episode) {
  if (tick<route_tick.load(std::memory_order_relaxed)+1000 ||
      route_writer.test_and_set(std::memory_order_acquire)) return;
  if (tick>=route_tick.load(std::memory_order_relaxed)+1000) {
    route_seq.fetch_add(1,std::memory_order_acq_rel);
    route_x.store(x,std::memory_order_relaxed);
    route_y.store(y,std::memory_order_relaxed);
    route_z.store(z,std::memory_order_relaxed);
    route_flags.store((valid && std::isfinite(x) && std::isfinite(y) && std::isfinite(z)?1u:0u) |
                      (vehicle?2u:0u) | ((wanted&7u)<<2) | ((episode&255u)<<8),std::memory_order_relaxed);
    route_tick.store(tick,std::memory_order_relaxed);
    route_seq.fetch_add(1,std::memory_order_release);
  }
  route_writer.clear(std::memory_order_release);
}
inline bool ReadRoute(RoutePoint& out) {
  const auto before=route_seq.load(std::memory_order_acquire);
  if (!before || before&1) return false;
  RoutePoint candidate{route_x.load(std::memory_order_relaxed),route_y.load(std::memory_order_relaxed),
                       route_z.load(std::memory_order_relaxed),route_flags.load(std::memory_order_relaxed),
                       route_tick.load(std::memory_order_relaxed)};
  if (route_seq.load(std::memory_order_acquire)!=before || !(candidate.flags&1)) return false;
  out=candidate; return true;
}
enum class Action { None, Start, Stop };
enum class Verb { Invalid, Start, Stop, AutoOn, AutoOff, Profile, Mark, Status };
inline Verb ParseVerb(const char* s) {
  if (!std::strcmp(s,"start")) return Verb::Start;
  if (!std::strcmp(s,"stop")) return Verb::Stop;
  if (!std::strcmp(s,"auto-on")) return Verb::AutoOn;
  if (!std::strcmp(s,"auto-off")) return Verb::AutoOff;
  if (!std::strcmp(s,"profile")) return Verb::Profile;
  if (!std::strcmp(s,"mark")) return Verb::Mark;
  if (!std::strcmp(s,"status")) return Verb::Status;
  return Verb::Invalid;
}
struct Command { uint64_t session=0, id=0; Verb verb=Verb::Invalid; unsigned arg=0; };
inline bool ParseCommand(const char* line, Command& c) {
  unsigned long long session=0,id=0; char word[16]{},extra=0; unsigned arg=0;
  if (std::sscanf(line,"%llu %llu %15s %u %c",&session,&id,word,&arg,&extra)!=4 || !session || !id) return false;
  const auto v=ParseVerb(word);
  if (v==Verb::Invalid || (v==Verb::Profile ? (arg<20 || arg>60) : arg!=0)) return false;
  c={uint64_t(session),uint64_t(id),v,arg}; return true;
}
// Pure controller, independently testable. Manual and automatic intervals
// are separate. No inferred pause from low FPS: freezes must count.
struct Controller {
  bool enabled=false, owned=false, inhibited=false;
  int64_t stable_ns=0, start_ns=0;
  Scene last=Scene::Unknown;
  Action Tick(int64_t now, Scene state, bool fresh, bool running, bool manual, Verb remote, unsigned duration) {
    if (state!=last) { stable_ns=0; if (state!=Scene::Candidate) inhibited=false; last=state; }
    if (state==Scene::Candidate && fresh) { if (!stable_ns) stable_ns=now; }
    else if (!running) stable_ns=0;
    if (remote==Verb::AutoOn) { enabled=true; inhibited=false; }
    if (remote==Verb::AutoOff) { enabled=false; if (running && owned) { owned=false; return Action::Stop; } }
    if (manual) { owned=false; inhibited=true; return running?Action::Stop:Action::Start; }
    if (remote==Verb::Stop) { inhibited=true; owned=false; return running?Action::Stop:Action::None; }
    if (remote==Verb::Start) { if (!running) { owned=false; return Action::Start; } return Action::None; }
    if (running && owned && (state==Scene::Frontend || (fresh && state==Scene::Unknown) || now-start_ns>=int64_t(duration)*1000000000ll)) {
      owned=false; stable_ns=0; return Action::Stop;
    }
    if (!running && enabled && !inhibited && state==Scene::Candidate && fresh && stable_ns && now-stable_ns>=5000000000ll) {
      owned=true; start_ns=now; return Action::Start;
    }
    return Action::None;
  }
};
struct WorstFrames {
  struct Entry {uint64_t frame=0; uint32_t us=0;};
  Entry entries[5]{};
  void Add(uint64_t frame,uint32_t us) {
    if (us<100000 || us<=entries[4].us) return;
    for (unsigned j=0;j<5;++j) if(us>entries[j].us) {
      for(unsigned i=4;i>j;--i) entries[i]=entries[i-1];
      entries[j]={frame,us}; break;
    }
  }
};
} // namespace rex::ps4dev
