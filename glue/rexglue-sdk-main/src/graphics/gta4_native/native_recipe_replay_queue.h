#pragma once

#include <cstddef>
#include <list>
#include <utility>

namespace rex::graphics::gta4_native {

enum class RecipeVisit { kConsumed, kWaitingForShader, kCompilerFull };

// Single-owner queue. A deferred record moves to the tail without copying its
// shader state. A full compiler leaves the exact unsubmitted record at the head.
template <class Record>
class NativeRecipeReplayQueue {
 public:
  void Add(Record record) {
    pending_.push_back(std::move(record));
    RestartScan();
  }
  void RestartScan() { remaining_ = pending_.size(); }
  bool NeedsScan() const { return remaining_ != 0; }

  template <class Visit>
  size_t Scan(size_t limit, Visit&& visit) {
    size_t count = 0;
    while (remaining_ && count < limit) {
      ++count;
      const RecipeVisit result = visit(pending_.front());
      if (result == RecipeVisit::kCompilerFull) break;
      if (result == RecipeVisit::kWaitingForShader) {
        pending_.splice(pending_.end(), pending_, pending_.begin());
      } else {
        pending_.pop_front();
      }
      --remaining_;
    }
    return count;
  }
 private:
  std::list<Record> pending_;
  size_t remaining_ = 0;
};

}  // namespace rex::graphics::gta4_native
