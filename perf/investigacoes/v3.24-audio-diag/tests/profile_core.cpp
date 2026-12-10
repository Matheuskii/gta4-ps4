#include <rex/audio/ps4_audio_profile_core.h>
#include <cassert>
#include <thread>
#include <vector>
#include <iostream>
using namespace rex::audio::profile;
int main(){
 Cell c;
 c.Record(100,60);c.Record(20,-1);c.Record(10,30);c.Record(0,1);
 Totals t;assert(c.Drain(t));assert(t.samples==4&&t.valid_cpu==2&&t.wall_us==130&&t.valid_wall_us==100&&t.cpu_us==61&&t.max_wall_us==100&&t.max_cpu_us==60);
 assert(c.Drain(t)&&t.samples==0);
 std::atomic<unsigned> running{4};
 std::vector<std::thread> workers;
 for(unsigned i=0;i<4;i++)workers.emplace_back([&]{for(unsigned j=0;j<100000;j++)c.Record(10,5);running.fetch_sub(1);});
 uint64_t count=0,drops=0,wall=0,cpu=0;
 auto drain=[&]{if(c.Drain(t)){count+=t.samples;drops+=t.dropped;wall+=t.wall_us;cpu+=t.cpu_us;assert(t.valid_cpu==t.samples&&t.wall_us==t.valid_wall_us);}};
 while(running.load())drain();
 for(auto& w:workers)w.join();
 drain();assert(count+drops==400000&&wall==10*count&&cpu==5*count);
 for(unsigned divisor:{4,8,16}){uint32_t state=0;unsigned sampled=0;for(unsigned i=0;i<1000000;i++)sampled+=Select(state,divisor);assert(sampled>900000/divisor&&sampled<1100000/divisor);std::cout<<"divisor "<<divisor<<" samples "<<sampled<<"\n";}
 std::cout<<"400000 concurrent records accounted: "<<count<<" recorded, "<<drops<<" dropped (stress contention), no silent loss\n";
}
