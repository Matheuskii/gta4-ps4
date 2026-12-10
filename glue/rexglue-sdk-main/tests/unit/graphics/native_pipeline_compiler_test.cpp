#include <catch2/catch_test_macros.hpp>

#include <atomic>
#include <future>
#include <stdexcept>

#include "graphics/gta4_native/native_pipeline_compiler.h"
#include "graphics/gta4_native/native_recipe_replay_queue.h"

TEST_CASE("pipeline replay bounds each pass and revisits missing shaders", "[gta4-native][pipeline-compiler]") {
  using namespace rex::graphics::gta4_native;
  NativeRecipeReplayQueue<int> replay;
  for (int id = 0; id < 422; ++id) replay.Add(id);

  std::vector<int> visits;
  while (replay.NeedsScan()) {
    const auto count = replay.Scan(16, [&](int id) {
      visits.push_back(id);
      return id % 2 ? RecipeVisit::kWaitingForShader : RecipeVisit::kConsumed;
    });
    REQUIRE(count > 0);
    REQUIRE(count <= 16);
  }
  REQUIRE(visits.size() == 422);
  for (int id = 0; id < 422; ++id) REQUIRE(visits[id] == id);

  replay.RestartScan();
  int expected = 1;
  REQUIRE(replay.Scan(16, [&](int id) {
    CHECK(id == expected);
    return RecipeVisit::kCompilerFull;
  }) == 1);
  while (replay.NeedsScan()) {
    replay.Scan(16, [&](int id) {
      CHECK(id == expected);
      expected += 2;
      return RecipeVisit::kConsumed;
    });
  }
  REQUIRE(expected == 423);
  replay.RestartScan();
  CHECK_FALSE(replay.NeedsScan());
}


using Compiler = rex::graphics::gta4_native::NativePipelineCompiler<int, int, std::hash<int>>;

TEST_CASE("pipeline compiler bounds admission and deduplicates exact demand",
          "[gta4-native][pipeline-compiler]") {
  Compiler compiler(2);
  std::promise<void> entered;
  std::promise<void> release;
  auto gate = release.get_future().share();
  std::atomic<int> calls{0};
  REQUIRE(compiler.Enqueue(1, [&] {
    entered.set_value();
    gate.wait();
    ++calls;
    return 10;
  }));
  entered.get_future().wait();
  CHECK(compiler.Enqueue(1, [&] { ++calls; return 100; }));
  CHECK(compiler.Enqueue(2, [] { return 20; }));
  CHECK_FALSE(compiler.Enqueue(3, [] { return 30; }));
  CHECK(compiler.Enqueue(3, [] { return 30; }, true));
  CHECK_FALSE(compiler.Contains(2));
  release.set_value();
  const auto demanded = compiler.Take(3, true);
  REQUIRE(demanded);
  CHECK(*demanded == 30);
  const auto first = compiler.Take(1, true);
  REQUIRE(first);
  CHECK(*first == 10);
  CHECK(calls == 1);
}

TEST_CASE("pipeline compiler joins active work and contains callback failures",
          "[gta4-native][pipeline-compiler]") {
  Compiler compiler(2);
  REQUIRE(compiler.Enqueue(1, []() -> int { throw std::runtime_error("cache I/O"); }));
  const auto failed = compiler.Take(1, true);
  REQUIRE(failed);
  CHECK(*failed == 0);
  std::promise<void> entered;
  std::promise<void> release;
  auto gate = release.get_future().share();
  std::atomic<bool> finished{false};
  REQUIRE(compiler.Enqueue(2, [&] {
    entered.set_value();
    gate.wait();
    finished = true;
    return 20;
  }));
  entered.get_future().wait();
  auto stop = std::async(std::launch::async, [&] { compiler.Stop(); });
  CHECK_FALSE(finished);
  release.set_value();
  stop.get();
  CHECK(finished);
  CHECK_FALSE(compiler.Enqueue(3, [] { return 30; }));
  const auto completed = compiler.TakeCompleted();
  REQUIRE(completed.size() == 1);
  CHECK(completed.front().second == 20);
}

TEST_CASE("pipeline compiler never evicts promoted or demanded work",
          "[gta4-native][pipeline-compiler]") {
  Compiler compiler(3, {}, 2);
  std::promise<void> entered, release;
  auto gate = release.get_future().share();
  REQUIRE(compiler.Enqueue(1, [&] { entered.set_value(); gate.wait(); return 10; }));
  entered.get_future().wait();
  CHECK(compiler.Enqueue(2, [] { return 20; }));
  CHECK_FALSE(compiler.Enqueue(3, [] { return 30; }));
  CHECK(compiler.Enqueue(2, [] { return 200; }, true));
  CHECK(compiler.Enqueue(3, [] { return 30; }, true));
  CHECK_FALSE(compiler.Enqueue(4, [] { return 40; }, true));
  CHECK(compiler.Contains(2));
  release.set_value();
  CHECK(compiler.Take(2, true) == 20);
  CHECK(compiler.Take(3, true) == 30);
  CHECK(compiler.Take(1, true) == 10);
}
