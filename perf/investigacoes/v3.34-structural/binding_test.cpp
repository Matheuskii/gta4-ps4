
#include <array>
#include <cassert>
#include <random>
#include <iostream>
#include <vector>
struct NativeCommand { bool temporal_scene_binding=false; bool tv=false; unsigned signature=0; unsigned value=0; bool valid=true; };
enum class NativeDescriptorBackend { kIndexed,kCached };
namespace performance { enum class Counter { kTextureBindingReuses }; }
bool TvCommandRole(const NativeCommand& x){return x.tv;}
bool prepared_inputs_equal(const NativeCommand& a,const NativeCommand& b){return a.valid&&a.signature==b.signature&&a.value==b.value;}
void CopyNativePreparedTextureBindings(const NativeCommand& a,NativeCommand& b,unsigned& x){assert(a.value==b.value); x=a.value;}
void AddNativeGpuProfileCounter(performance::Counter){}
struct Result {std::vector<unsigned> sources; unsigned slot_calls=0;};

Result baseline(std::vector<NativeCommand> draws, bool use_prepared_draw_cache,bool native_descriptor_paging_,bool reuse_prepared_bindings,NativeDescriptorBackend native_descriptor_backend_) {
 Result r;
 unsigned room_light_bindings_issued_=0;
 const NativeCommand* previous_prepared_draw=nullptr;
 std::array<const NativeCommand*,128> prepared_draw_cache{};
 auto prepared_draw_slot=[&](const NativeCommand& d){++r.slot_calls;return size_t(d.signature%128);};
 for(auto& command:draws){
 if(command.signature==999){previous_prepared_draw=nullptr;prepared_draw_cache.fill(nullptr);r.sources.push_back(0);continue;}
 r.sources.push_back(1);
     const bool eligible_reuse = reuse_prepared_bindings && !command.temporal_scene_binding &&
                                !TvCommandRole(command);
    const size_t prepared_slot = use_prepared_draw_cache && eligible_reuse ? prepared_draw_slot(command) : 0;
    if (eligible_reuse &&
        native_descriptor_backend_ == NativeDescriptorBackend::kIndexed && native_descriptor_paging_) {
      const NativeCommand* source = nullptr;
      if (previous_prepared_draw && !previous_prepared_draw->temporal_scene_binding && !TvCommandRole(*previous_prepared_draw) &&
          prepared_inputs_equal(*previous_prepared_draw, command)) {
        source = previous_prepared_draw;
      } else if (const NativeCommand* cached = use_prepared_draw_cache
                                                   ? prepared_draw_cache[prepared_slot] : nullptr;
                 cached && cached != previous_prepared_draw && !cached->temporal_scene_binding && !TvCommandRole(*cached) &&
                 prepared_inputs_equal(*cached, command)) {
        source = cached;
      }
      if (source) {
        CopyNativePreparedTextureBindings(*source, command, room_light_bindings_issued_);
        AddNativeGpuProfileCounter(performance::Counter::kTextureBindingReuses);
        previous_prepared_draw = source;
        continue;
      }
    }

 r.sources.back()=2;
 if(eligible_reuse && command.valid){previous_prepared_draw=&command;if(use_prepared_draw_cache)prepared_draw_cache[prepared_slot]=&command;}
 }
 return r;
}

Result candidate(std::vector<NativeCommand> draws, bool use_prepared_draw_cache,bool native_descriptor_paging_,bool reuse_prepared_bindings,NativeDescriptorBackend native_descriptor_backend_) {
 Result r;
 unsigned room_light_bindings_issued_=0;
 const NativeCommand* previous_prepared_draw=nullptr;
 std::array<const NativeCommand*,128> prepared_draw_cache{};
 auto prepared_draw_slot=[&](const NativeCommand& d){++r.slot_calls;return size_t(d.signature%128);};
 for(auto& command:draws){
 if(command.signature==999){previous_prepared_draw=nullptr;prepared_draw_cache.fill(nullptr);r.sources.push_back(0);continue;}
 r.sources.push_back(1);
     const bool eligible_reuse = reuse_prepared_bindings && !command.temporal_scene_binding &&
                                !TvCommandRole(command);
    const bool indexed_reuse = eligible_reuse &&
        native_descriptor_backend_ == NativeDescriptorBackend::kIndexed && native_descriptor_paging_;
    // Adjacent exact hits already have all bindings. Do not compute a cache
    // slot (which can hash active texture pointers) until the hit fails.
    if (indexed_reuse && previous_prepared_draw &&
        !previous_prepared_draw->temporal_scene_binding && !TvCommandRole(*previous_prepared_draw) &&
        prepared_inputs_equal(*previous_prepared_draw, command)) {
      CopyNativePreparedTextureBindings(*previous_prepared_draw, command, room_light_bindings_issued_);
      AddNativeGpuProfileCounter(performance::Counter::kTextureBindingReuses);
      continue;
    }
    const size_t prepared_slot = use_prepared_draw_cache && eligible_reuse ? prepared_draw_slot(command) : 0;
    if (indexed_reuse) {
      const NativeCommand* source = nullptr;
      if (const NativeCommand* cached = use_prepared_draw_cache
                                                   ? prepared_draw_cache[prepared_slot] : nullptr;
                 cached && cached != previous_prepared_draw && !cached->temporal_scene_binding && !TvCommandRole(*cached) &&
                 prepared_inputs_equal(*cached, command)) {
        source = cached;
      }
      if (source) {
        CopyNativePreparedTextureBindings(*source, command, room_light_bindings_issued_);
        AddNativeGpuProfileCounter(performance::Counter::kTextureBindingReuses);
        previous_prepared_draw = source;
        continue;
      }
    }

 r.sources.back()=2;
 if(eligible_reuse && command.valid){previous_prepared_draw=&command;if(use_prepared_draw_cache)prepared_draw_cache[prepared_slot]=&command;}
 }
 return r;
}

int main(){
 std::mt19937 r(341); unsigned saved=0; unsigned cases=0;
 for(unsigned j=0;j<5000;j++){
 std::vector<NativeCommand> draws;
 for(unsigned i=0;i<200;i++){
 if(i && r()%3==0)draws.push_back(draws.back());
 else draws.push_back({r()%8==0,r()%11==0,r()%53==0?999u:unsigned(r()%16),unsigned(r()%4),r()%9!=0});
 }
 for(unsigned mode=0;mode<16;mode++){
 auto backend=mode&8?NativeDescriptorBackend::kCached:NativeDescriptorBackend::kIndexed;
 auto a=baseline(draws,mode&1,mode&2,mode&4,backend),b=candidate(draws,mode&1,mode&2,mode&4,backend);
 assert(a.sources==b.sources);assert(a.slot_calls>=b.slot_calls);saved+=a.slot_calls-b.slot_calls;cases+=draws.size();
 }
 }
 std::cout<<cases<<" modeled draw decisions equivalent; "<<saved<<" avoided slot calculations\n";
}
