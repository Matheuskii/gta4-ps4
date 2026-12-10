#pragma once
#include <cstdint>
#include <rex/platform.h>

namespace rex::ps4_probe {
enum class Kind : uint8_t { kHeartbeat, kRecorder, kTexture, kMixer, kDmemWait, kDmemCommit,
                            kLargeMap, kFileRead, kCount };
struct Usage {
  int64_t utime_us = 0, stime_us = 0, minflt = 0, majflt = 0, nvcsw = 0, nivcsw = 0;
};
struct Mark {
  uint64_t tsc = 0;
  Usage usage{};
  int32_t cpu = -1;
  int8_t who = -1;
};
#if REX_PLATFORM_PS4
void Start();
void Stop();
void Flush();
Mark Begin(bool usage = true);
uint64_t End(Kind kind, const Mark& begin, uint64_t id, uint64_t aux = 0);
#else
inline void Start() {}
inline void Stop() {}
inline void Flush() {}
inline Mark Begin(bool = true) { return {}; }
inline uint64_t End(Kind, const Mark&, uint64_t, uint64_t = 0) { return 0; }
#endif
// Declare before the lock it measures, so its destructor runs after unlock.
struct Scope {
  Kind kind;
  uint64_t id, aux;
  Mark mark;
  Scope(Kind k, uint64_t i, uint64_t a = 0, bool usage = false)
      : kind(k), id(i), aux(a), mark(Begin(usage)) {}
  ~Scope() { End(kind, mark, id, aux); }
  Scope(const Scope&) = delete;
  Scope& operator=(const Scope&) = delete;
};
}  // namespace rex::ps4_probe
