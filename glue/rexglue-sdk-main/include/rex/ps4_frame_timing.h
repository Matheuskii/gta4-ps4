#pragma once

#include <atomic>
#include <cstdint>

namespace rex::ps4_frame_timing {
struct KernelWait {
  uint64_t us = 0;
  uint32_t caller = 0, first_type = 0, first_handle = 0, object_count = 0;
};

// Wait completion and guest present both run on the submitting thread.
inline thread_local KernelWait longest_wait;
// These belong to the calling thread until its next guest present.
struct SubmissionWaits {
  uint64_t poll_us = 0, queue_full_us = 0, capture_lock_us = 0, queue_lock_us = 0;
  uint64_t texture_reply_us = 0;
};
inline thread_local SubmissionWaits submission_waits;
inline std::atomic<uint64_t> other_poll_us{0};
// Publish the frame ID with its time so the overlay can never mix two frames.
inline std::atomic<uint64_t> last_present{0};
}  // namespace rex::ps4_frame_timing
