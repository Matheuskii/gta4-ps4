#pragma once
#include <array>
#include <cstddef>
#include <deque>

namespace rex::audio::ps4 {
// The normal path fits the maximum number of producer credits. Keep FIFO
// semantics even for a misbehaving guest which submits outside its credits.
template<typename T, size_t Capacity>
class InlineFrameQueue {
  static_assert(Capacity > 0);
 public:
  bool empty() const { return count_ == 0 && overflow_.empty(); }
  size_t size() const { return count_ + overflow_.size(); }
  void push(T value) {
    if (count_ == Capacity || !overflow_.empty()) {
      overflow_.push_back(value);
    } else {
      slots_[(head_ + count_) % Capacity] = value;
      ++count_;
    }
  }
  T front() const { return count_ ? slots_[head_] : overflow_.front(); }
  void pop() {
    if (count_) {
      head_ = (head_ + 1) % Capacity;
      --count_;
    } else {
      overflow_.pop_front();
    }
  }
 private:
  std::array<T, Capacity> slots_{};
  size_t head_ = 0, count_ = 0;
  std::deque<T> overflow_;
};
}  // namespace rex::audio::ps4
