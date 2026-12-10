#include <rex/audio/ps4_peak_window.h>
#include <rex/audio/ps4_xma_mask.h>
#include <array>
#include <cassert>
#include <chrono>
#include <cstring>
#include <iostream>
#include <random>
#include <vector>
using namespace rex::audio;
__attribute__((noinline)) void old_peak(const float* a,float* p,float* s){
 for(unsigned k=0;k<276;k++)p[k]=(k%21==0)?a[k]:std::max(p[k-1],a[k]);
 s[275]=a[275];
 for(unsigned k=275;k>0;k--){unsigned i=k-1;s[i]=((i+1)%21==0)?a[i]:std::max(a[i],s[i+1]);}
}
__attribute__((noinline)) void new_peak(const float* a,float* p,float* s){peak::PrefixSuffix21(a,p,s);}
int main(){
 std::mt19937 rng(0x324);
 std::array<float,276> a,p0,p1,s0,s1;
 for(unsigned mode=0;mode<4;mode++){
  _mm_setcsr((_mm_getcsr() & ~(0x6040u|0x8000u))|(mode<<13));
  for(unsigned k=0;k<20000;k++){
   for(auto& x:a){uint32_t b=rng()&0x7fffffff; if(b>0x7f800000)b=0x7f800000; x=std::bit_cast<float>(b);}
   if(k%7==0)a.fill(0); if(k%11==0)a.fill(std::bit_cast<float>(1u));
   if(k%13==0)a.fill(std::bit_cast<float>(0x7f800000u));
   old_peak(a.data(),p0.data(),s0.data());new_peak(a.data(),p1.data(),s1.data());
   assert(!memcmp(p0.data(),p1.data(),sizeof p0));assert(!memcmp(s0.data(),s1.data(),sizeof s0));
  }
 }
 _mm_setcsr(_mm_getcsr()&~0x6000u);
 for(unsigned j=0;j<1000000;j++){
  uint32_t m=j<65536?j:rng();std::array<unsigned,32> old{},cur{};unsigned n=0,c=0;
  for(unsigned i=0;i<32;i++)if(m&(1u<<i))old[n++]=i;
  ForXmaBits(m,[&](unsigned i){cur[c++]=i;});
  assert(n==c&&old==cur);
 }
 std::cout<<"80000 windows byte-exact, 1000000 masks same ascending order\n";
 for(unsigned j=0;j<6;j++){
  for(unsigned k=0;k<276;k++)a[k]=float(rng()%10000)/10000.f;
  for(auto f: (j%2?std::array{new_peak,old_peak}:std::array{old_peak,new_peak})){
   auto t=std::chrono::steady_clock::now();float sum=0;
   for(unsigned i=0;i<150000;i++){f(a.data(),p0.data(),s0.data());sum+=p0[i%276];asm volatile("" : : "g"(sum) : "memory");}
   auto us=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-t).count();
   std::cout<<(f==old_peak?"old":"new")<<" us="<<us<<" sum="<<sum<<"\n";
  }
 }
}
