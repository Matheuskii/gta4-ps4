#pragma once
#include <condition_variable>
#include <functional>
#include <mutex>
#include <thread>
#include <utility>

namespace rex::graphics::gta4_native {
// One producer and one recording thread. Each job is consumed before the
// producer ends its render pass, including when recording fails.
class Ps4PassWorker {
 public:
  Ps4PassWorker() : thread_([this] { Run(); }) {}
  ~Ps4PassWorker() {
    {
      std::lock_guard lock(mutex_);
      stop_ = true;
    }
    cv_.notify_one();
    thread_.join();
  }
  void Start(std::function<bool()> record) {
    {
      std::lock_guard lock(mutex_);
      done_ = false;
      job_ = std::move(record);
    }
    cv_.notify_one();
  }
  bool Finish() {
    std::unique_lock lock(mutex_);
    cv_.wait(lock, [&] { return done_; });
    return success_;
  }
 private:
  void Run() {
    std::unique_lock lock(mutex_);
    for (;;) {
      cv_.wait(lock, [&] { return stop_ || job_; });
      if (!job_ && stop_) return;
      auto job = std::exchange(job_, {});
      lock.unlock();
      const bool success = job();
      lock.lock();
      success_ = success;
      done_ = true;
      cv_.notify_one();
    }
  }
  std::mutex mutex_;
  std::condition_variable cv_;
  std::function<bool()> job_;
  bool stop_ = false, done_ = false, success_ = false;
  std::thread thread_;
};
}  // namespace rex::graphics::gta4_native
