#include <rex/audio/ps4_audio_core_policy.h>
#include <cassert>
#include <iostream>
using rex::audio::CallbackOutsideMixer;
int main(){
 unsigned count=0;
 for(unsigned process=1;process<128;process++)
  for(unsigned core=0;core<7;core++){
   unsigned mix=1u<<core;
   if(!(process&mix)||!(process&~mix))continue;
   for(unsigned request=0;request<128;request++){
    auto selected=CallbackOutsideMixer(process,mix,request);
    assert(selected && !(selected&~process) && !(selected&mix));
    if(request&process&~mix)assert(selected==(request&process&~mix));
    else assert(selected==(process&~mix));
    ++count;
   }
  }
 assert(CallbackOutsideMixer(0x7f,0x20,0x30)==0x10);
 std::cout<<"Mask combinations checked: "<<count<<"\n";
}
