#include <vector>
#include <cassert>
#include <random>
#include <iostream>
#include <memory>
#include <atomic>
#include <algorithm>
struct Count {static inline unsigned alloc=0,free=0;};
template<class T> struct A {
 using value_type=T;
 A()=default; template<class U>A(const A<U>&){}
 T* allocate(size_t n){++Count::alloc;return std::allocator<T>{}.allocate(n);}
 void deallocate(T* p,size_t n){++Count::free;std::allocator<T>{}.deallocate(p,n);}
 template<class U>bool operator==(const A<U>&)const{return true;}
};
struct Decoder{unsigned id;};
using V=std::vector<Decoder*,A<Decoder*>>;
int main(){
 for(bool recycle:{false,true}){
  Count::alloc=Count::free=0;
  unsigned next=0,freed=0;
  std::mt19937 r(123);
  {V pending,scratch;std::vector<unsigned> order;
  for(unsigned i=0;i<10000;i++){
   const unsigned n=i%211==0?400:r()%19;
   for(unsigned j=0;j<n;j++)pending.push_back(new Decoder{next++});
   V retired;
   if(recycle)scratch.swap(retired);
   retired.swap(pending);
   for(auto* p:retired){assert(p->id==freed++);delete p;}
   if(recycle){retired.clear();if(retired.capacity()<=256)scratch.swap(retired);else V().swap(retired);}
   assert(pending.empty()&&scratch.empty()&&scratch.capacity()<=256);
  }
  assert(next==freed);
  std::cout<<"recycle="<<recycle<<" freed="<<freed<<" vector-allocs="<<Count::alloc<<"\n";}
  assert(Count::alloc==Count::free);
 }
}
