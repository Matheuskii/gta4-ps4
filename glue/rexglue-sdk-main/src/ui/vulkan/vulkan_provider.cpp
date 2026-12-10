/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2025 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 *
 * @modified    Tom Clay, 2026 - Adapted for ReXGlue runtime
 */

#include <algorithm>
#include <vector>

#include <rex/cvar.h>
#include <rex/diagnostics/policy.h>
#include <rex/logging.h>
#include <rex/platform.h>
#include <rex/ui/vulkan/immediate_drawer.h>
#include <rex/ui/vulkan/presenter.h>
#include <rex/ui/vulkan/provider.h>
#if REX_PLATFORM_PS4
#include <cstdio>
#include <orbis/libkernel.h>
#include <ctime>
extern "C" FILE* mesa_log_get_file(void);
extern "C" void ac_orbis_note(const char* msg);

#endif

REXCVAR_DEFINE_BOOL(vulkan_validation_enabled, false, "UI/Vulkan",
                    "Enable Vulkan validation layers")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

REXCVAR_DEFINE_INT32(vulkan_device, -1, "UI/Vulkan", "Vulkan device index (-1 for auto selection)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

REXCVAR_DEFINE_BOOL(vulkan_prefer_geometry_shader, true, "UI/Vulkan",
                    "Prefer physical devices supporting geometryShader when auto-selecting")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(
    vulkan_prefer_fragment_stores_and_atomics, true, "UI/Vulkan",
    "Prefer physical devices supporting fragmentStoresAndAtomics when auto-selecting")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(vulkan_prefer_vertex_pipeline_stores_and_atomics, true, "UI/Vulkan",
                    "Prefer physical devices supporting vertexPipelineStoresAndAtomics when "
                    "auto-selecting")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(vulkan_prefer_fill_mode_non_solid, true, "UI/Vulkan",
                    "Prefer physical devices supporting fillModeNonSolid when auto-selecting")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

#if REX_PLATFORM_PS4
#include <cstdlib>
#include <string>
// The PS4 driver puts all GPU memory in one direct-memory arena, from a ladder
// that tops out at 1 GiB; ORBIS_ARENA_MIB asks for a size instead.
// The console config measured with 1536 MiB; 0 leaves the driver's 1024 MiB
// ladder, which ran out during play.
REXCVAR_DEFINE_BOOL(ps4_radv_va_linear, false, "UI/Vulkan",
                    "Diagnostic: use corrected linear VA search instead of indexed first-fit")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(ps4_radv_va_verify_index, false, "UI/Vulkan",
                    "Diagnostic: compare every indexed VA search with its linear reference")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(ps4_radv_file_log, true, "UI/Vulkan",
                    "Write RADV/Mesa reports to a separate file before instance creation")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(ps4_radv_dead_pointer_check, false, "UI/Vulkan",
                    "Diagnostic only: scan submitted shader addresses for stale BOs")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_UINT32(ps4_radv_trace_submits, 8, "UI/Vulkan",
                      "Diagnostic submit trace length, 0 means every submission when trace enabled")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(ps4_radv_trace, false, "UI/Vulkan", "Enable verbose RADV submission tracing")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_BOOL(ps4_radv_count_api, false, "UI/Vulkan", "Enable optional fine-grain RADV API counters")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
REXCVAR_DEFINE_UINT32(ps4_gpu_arena_mib, 1536, "UI/Vulkan",
                      "PS4: GPU memory arena size in MiB (0 leaves the driver's 1024 MiB ladder)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
#endif

namespace rex {
namespace ui {
namespace vulkan {

#if REX_PLATFORM_PS4
namespace {
void Ps4VulkanInitTrace(const char* stage, uint64_t value = 0) {
  char line[192];
  std::snprintf(line, sizeof(line), "[PS4 Vulkan init] %s value=%llx\n", stage,
                static_cast<unsigned long long>(value));
  sceKernelDebugOutText(0, line);
}
}  // namespace
#endif

std::unique_ptr<VulkanProvider> VulkanProvider::Create(const bool with_gpu_emulation,
                                                       const bool with_presentation,
                                                       const bool with_native_shader_support,
                                                       const bool with_dynamic_rendering) {
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("provider-create-begin");
  if (REXCVAR_GET(ps4_radv_file_log)) {
    setenv("MESA_LOG", "file", 1);
    setenv("MESA_LOG_LEVEL", "info", 1);
    // Mesa opens the file with "w". Give every launch its own name so a
    // restarted title cannot erase the previous crash's driver report.
    char path[192];
    std::snprintf(path, sizeof(path), "/data/LibertyRecomp/logs/radv-v3.22-%llu.log",
                  static_cast<unsigned long long>(std::time(nullptr)));
    setenv("MESA_LOG_FILE", path, 1);
    REXLOG_WARN("ps4 radv log-path: {}", path);
  }
  setenv("ORBIS_DUMP_HUNG", "1", 1);
  if (REXCVAR_GET(ps4_radv_va_linear)) setenv("ORBIS_VA_LINEAR", "1", 1);
  else unsetenv("ORBIS_VA_LINEAR");
  if (REXCVAR_GET(ps4_radv_va_verify_index)) setenv("ORBIS_VA_VERIFY_INDEX", "1", 1);
  else unsetenv("ORBIS_VA_VERIFY_INDEX");
  REXLOG_WARN("ps4 radv allocator: indexed={} verify={} patched-lifetime=true",
              !REXCVAR_GET(ps4_radv_va_linear), REXCVAR_GET(ps4_radv_va_verify_index));

  if (REXCVAR_GET(ps4_radv_dead_pointer_check)) setenv("ORBIS_CHECK_DEAD_PTRS", "1", 1);
  else unsetenv("ORBIS_CHECK_DEAD_PTRS");
  if (REXCVAR_GET(ps4_radv_trace)) {
    setenv("ORBIS_DRM_TRACE", "1", 1);
    setenv("ORBIS_TRACE_SUBMITS", std::to_string(REXCVAR_GET(ps4_radv_trace_submits)).c_str(), 1);
  } else setenv("ORBIS_DRM_TRACE", "0", 1);
  if (REXCVAR_GET(ps4_radv_count_api)) setenv("ORBIS_COUNT_API", "1", 1);
  else unsetenv("ORBIS_COUNT_API");
  REXLOG_WARN("ps4 radv: file-log={} dead-pointer-check={} trace={} count-api={} staging=2MiB slots=16",
              REXCVAR_GET(ps4_radv_file_log), REXCVAR_GET(ps4_radv_dead_pointer_check),
              REXCVAR_GET(ps4_radv_trace), REXCVAR_GET(ps4_radv_count_api));

  if (const uint32_t arena_mib = REXCVAR_GET(ps4_gpu_arena_mib)) {
    setenv("ORBIS_ARENA_MIB", std::to_string(arena_mib).c_str(), 1);
    Ps4VulkanInitTrace("arena-mib", arena_mib);
  }
#endif
  std::unique_ptr<VulkanProvider> provider(new VulkanProvider());

  const bool enable_validation =
      rex::diagnostics::IsEnabled(rex::diagnostics::Category::kVulkan) &&
      REXCVAR_GET(vulkan_validation_enabled);
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("instance-create-begin");
#endif
  provider->vulkan_instance_ =
      VulkanInstance::Create(with_presentation, enable_validation);
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("instance-create-end", provider->vulkan_instance_ != nullptr);
#endif
  if (!provider->vulkan_instance_) {
    return nullptr;
  }
#if REX_PLATFORM_PS4
  if (REXCVAR_GET(ps4_radv_file_log)) {
    FILE* const stream = mesa_log_get_file();
    REXLOG_WARN("ps4 radv log-ready: {}", stream && stream != stderr && stream != stdout);
    ac_orbis_note("Liberty Recompiled slim-v3.22-cpu: instance initialized");
  }
#endif

  std::vector<VkPhysicalDevice> physical_devices;
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("enumerate-devices-begin");
#endif
  provider->vulkan_instance_->EnumeratePhysicalDevices(physical_devices);
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("enumerate-devices-end", physical_devices.size());
#endif

  if (physical_devices.empty()) {
    REXLOG_WARN("No Vulkan physical devices available");
    return nullptr;
  }

  const VulkanInstance::Functions& ifn = provider->vulkan_instance_->functions();

  REXLOG_WARN(
      "Available Vulkan physical devices (use the 'vulkan_device' "
      "configuration variable to force a specific device):");
  for (size_t physical_device_index = 0; physical_device_index < physical_devices.size();
       ++physical_device_index) {
    VkPhysicalDeviceProperties physical_device_properties;
    ifn.vkGetPhysicalDeviceProperties(physical_devices[physical_device_index],
                                      &physical_device_properties);
    REXLOG_WARN("* {}: {}", physical_device_index, physical_device_properties.deviceName);
#if REX_PLATFORM_PS4
    VkPhysicalDeviceFeatures features{};
    VkPhysicalDeviceMemoryProperties memory{};
    const auto physical = physical_devices[physical_device_index];
    ifn.vkGetPhysicalDeviceFeatures(physical, &features);
    ifn.vkGetPhysicalDeviceMemoryProperties(physical, &memory);
    const auto& limits = physical_device_properties.limits;
    REXLOG_WARN("ps4 radv caps: api={} driver={} max-allocations={} max-indirect={} "
                "multi-draw={} first-instance={} granularity={} ubo-alignment={}",
                physical_device_properties.apiVersion, physical_device_properties.driverVersion,
                limits.maxMemoryAllocationCount, limits.maxDrawIndirectCount,
                bool(features.multiDrawIndirect), bool(features.drawIndirectFirstInstance),
                limits.bufferImageGranularity, limits.minUniformBufferOffsetAlignment);
    for (uint32_t heap = 0; heap < memory.memoryHeapCount; ++heap)
      REXLOG_WARN("ps4 radv heap: index={} bytes={} flags={}", heap,
                  memory.memoryHeaps[heap].size, uint32_t(memory.memoryHeaps[heap].flags));
    for (uint32_t type = 0; type < memory.memoryTypeCount; ++type)
      REXLOG_WARN("ps4 radv type: index={} heap={} flags={}", type,
                  memory.memoryTypes[type].heapIndex, uint32_t(memory.memoryTypes[type].propertyFlags));
#endif

  }

  if (REXCVAR_GET(vulkan_device) >= 0 &&
      uint32_t(REXCVAR_GET(vulkan_device)) < physical_devices.size()) {
    provider->vulkan_device_ = VulkanDevice::CreateIfSupported(
        provider->vulkan_instance_.get(), physical_devices[REXCVAR_GET(vulkan_device)],
        with_gpu_emulation, with_presentation, with_native_shader_support,
        with_dynamic_rendering);
  }

  if (!provider->vulkan_device_) {
    std::vector<VkPhysicalDevice> physical_devices_ordered = physical_devices;
    bool prefer_geometry_shader = REXCVAR_GET(vulkan_prefer_geometry_shader);
    bool prefer_fragment_stores = REXCVAR_GET(vulkan_prefer_fragment_stores_and_atomics);
    bool prefer_vertex_stores = REXCVAR_GET(vulkan_prefer_vertex_pipeline_stores_and_atomics);
    bool prefer_fill_mode_non_solid = REXCVAR_GET(vulkan_prefer_fill_mode_non_solid);
    if (with_gpu_emulation && physical_devices.size() > 1 &&
        (prefer_geometry_shader || prefer_fragment_stores || prefer_vertex_stores ||
         prefer_fill_mode_non_solid)) {
      struct PhysicalDeviceScore {
        VkPhysicalDevice physical_device;
        uint32_t score;
      };
      std::vector<PhysicalDeviceScore> scored_devices;
      scored_devices.reserve(physical_devices.size());
      for (const VkPhysicalDevice physical_device : physical_devices) {
        VkPhysicalDeviceFeatures supported_features = {};
        ifn.vkGetPhysicalDeviceFeatures(physical_device, &supported_features);
        uint32_t score = 0;
        if (prefer_geometry_shader && supported_features.geometryShader) {
          ++score;
        }
        if (prefer_fragment_stores && supported_features.fragmentStoresAndAtomics) {
          ++score;
        }
        if (prefer_vertex_stores && supported_features.vertexPipelineStoresAndAtomics) {
          ++score;
        }
        if (prefer_fill_mode_non_solid && supported_features.fillModeNonSolid) {
          ++score;
        }
        scored_devices.push_back({physical_device, score});
      }

      std::stable_sort(scored_devices.begin(), scored_devices.end(),
                       [](const PhysicalDeviceScore& a, const PhysicalDeviceScore& b) {
                         return a.score > b.score;
                       });

      if (!scored_devices.empty() && scored_devices.front().score != scored_devices.back().score) {
        physical_devices_ordered.clear();
        physical_devices_ordered.reserve(scored_devices.size());
        for (const PhysicalDeviceScore& scored_device : scored_devices) {
          physical_devices_ordered.push_back(scored_device.physical_device);
        }
      }
    }

#if REX_PLATFORM_PS4
    Ps4VulkanInitTrace("logical-device-create-begin", physical_devices_ordered.size());
#endif
    for (const VkPhysicalDevice physical_device : physical_devices_ordered) {
      provider->vulkan_device_ = VulkanDevice::CreateIfSupported(
          provider->vulkan_instance_.get(), physical_device, with_gpu_emulation, with_presentation,
          with_native_shader_support, with_dynamic_rendering);
      if (provider->vulkan_device_) {
        break;
      }
    }
#if REX_PLATFORM_PS4
    Ps4VulkanInitTrace("logical-device-create-end", provider->vulkan_device_ != nullptr);
#endif

    if (!provider->vulkan_device_) {
      REXLOG_WARN(
          "Couldn't choose a compatible Vulkan physical device or initialize a "
          "Vulkan logical device");
      return nullptr;
    }
  }

  if (with_presentation) {
#if REX_PLATFORM_PS4
    Ps4VulkanInitTrace("ui-samplers-create-begin");
#endif
    provider->ui_samplers_ = UISamplers::Create(provider->vulkan_device_.get());
#if REX_PLATFORM_PS4
    Ps4VulkanInitTrace("ui-samplers-create-end", provider->ui_samplers_ != nullptr);
#endif
    if (!provider->ui_samplers_) {
      return nullptr;
    }
  }

#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("provider-create-end");
#endif
  return provider;
}

std::unique_ptr<Presenter> VulkanProvider::CreatePresenter(
    Presenter::HostGpuLossCallback host_gpu_loss_callback) {
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("presenter-create-begin");
#endif
  auto presenter = VulkanPresenter::Create(host_gpu_loss_callback, vulkan_device(), ui_samplers());
#if REX_PLATFORM_PS4
  Ps4VulkanInitTrace("presenter-create-end", presenter != nullptr);
#endif
  return presenter;
}

std::unique_ptr<ImmediateDrawer> VulkanProvider::CreateImmediateDrawer() {
  return VulkanImmediateDrawer::Create(vulkan_device(), ui_samplers());
}

}  // namespace vulkan
}  // namespace ui
}  // namespace rex
