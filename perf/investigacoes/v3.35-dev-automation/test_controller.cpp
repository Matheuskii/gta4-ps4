#include <rex/ps4_dev_automation.h>
#include <cassert>
#include <cstdio>
#include <thread>
#include <atomic>
using namespace rex::ps4dev;
static constexpr int64_t S=1000000000ll;
int main() {
  Controller c; c.enabled=true;
  assert(c.Tick(1*S,Scene::Frontend,true,false,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(2*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(6*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(7*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::Start);
  assert(c.owned);
  // Stale input during a real freeze must not exclude the freeze.
  assert(c.Tick(12*S,Scene::Candidate,false,true,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(13*S,Scene::Frontend,true,true,false,Verb::Invalid,185)==Action::Stop);
  assert(!c.owned);
  assert(c.Tick(14*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(19*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::Start);
  assert(c.Tick(203*S,Scene::Candidate,true,true,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(204*S,Scene::Candidate,true,true,false,Verb::Invalid,185)==Action::Stop);
  assert(c.Tick(205*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(210*S,Scene::Candidate,true,false,false,Verb::Invalid,185)==Action::Start);
  assert(c.Tick(211*S,Scene::Candidate,true,true,false,Verb::AutoOff,185)==Action::Stop);
  assert(!c.enabled && !c.owned);
  assert(c.Tick(212*S,Scene::Candidate,true,false,true,Verb::Invalid,185)==Action::Start);
  assert(!c.owned);
  assert(c.Tick(500*S,Scene::Frontend,true,true,false,Verb::Invalid,185)==Action::None);
  assert(c.Tick(501*S,Scene::Frontend,true,true,true,Verb::Invalid,185)==Action::Stop);
  assert(c.Tick(502*S,Scene::Frontend,true,false,false,Verb::Start,185)==Action::Start);
  assert(c.Tick(503*S,Scene::Frontend,true,true,false,Verb::Stop,185)==Action::Stop);
  Command cmd;
  assert(ParseCommand("12 34 profile 30\n",cmd) && cmd.verb==Verb::Profile && cmd.arg==30);
  assert(ParseCommand("12 35 mark 0\n",cmd) && cmd.verb==Verb::Mark);
  assert(!ParseCommand("12 34 profile 61\n",cmd));
  assert(!ParseCommand("12 34 profile 19\n",cmd));
  assert(!ParseCommand("12 34 shell 0\n",cmd));
  assert(!ParseCommand("12 34 mark 0 extra\n",cmd));
  assert(!ParseCommand("12 0 start 0\n",cmd));
  assert(!ParseCommand("12 34 start 1\n",cmd));
  WorstFrames worst;
  for(unsigned i=1;i<=20;++i) worst.Add(i,100000+i*1000);
  for(unsigned i=0;i<5;++i) assert(worst.entries[i].frame==20-i && worst.entries[i].us==120000-i*1000);
  Publish(true,false,false);
  assert(scene.load()==uint8_t(Scene::Frontend));
  Publish(false,true,false);
  assert(scene.load()==uint8_t(Scene::Candidate));
  Publish(false,true,true);
  assert(scene.load()==uint8_t(Scene::Unknown));
  RoutePoint point;
  assert(!ReadRoute(point));
  PublishRoute(1000,true,1,2,3,true,4,2);
  assert(ReadRoute(point) && point.x==1 && point.y==2 && point.z==3 && point.tick_ms==1000);
  assert((point.flags&2) && ((point.flags>>2)&7)==4 && ((point.flags>>8)&255)==2);
  PublishRoute(1500,true,5,6,7,false,0,0);
  assert(ReadRoute(point) && point.x==1);
  PublishRoute(2000,false,1,2,3,false,0,0);
  assert(!ReadRoute(point));
  // Stress the atomic handoff. Coordinates share one serial and must agree.
  std::atomic<bool> done=false; std::atomic<unsigned> reads=0;
  std::thread writer([&] {
    for (uint64_t i=3;i<100003;++i) PublishRoute(i*1000,true,float(i),float(i)*2,float(i)*3,false,0,0);
    done.store(true,std::memory_order_release);
  });
  while(!done.load(std::memory_order_acquire)) {
    if(ReadRoute(point)) { assert(point.y==point.x*2 && point.z==point.x*3); ++reads; }
  }
  writer.join();
  assert(ReadRoute(point) && point.x==100002);
  std::printf("PASS: state machine, command allowlist, top-5, scene, 100000 position publications; reads=%u\n",reads.load());
}
