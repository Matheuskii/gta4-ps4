#include <rex/ui/ps4_present_cadence.h>
#include <cassert>
#include <iostream>
using rex::ui::Ps4Cadence;
int main(){
 Ps4Cadence c;
 c.Note(1000000,1,true);
 c.Note(34000000,1,true);
 c.Note(68000000,2,true);
 c.Note(101000000,2,true);
 c.Note(134000000,4,true);
 assert(c.unique==3&&c.repeat==2&&c.missing==1&&c.interval_count==2&&c.maximum_us==67000&&c.Quantile(50)==66&&c.Quantile(95)==67);
 c.ResetWindow(140000000);
 c.Note(150000000,4,true);
 c.Note(200000000,5,true);
 assert(c.repeat==1&&c.unique==1&&c.interval_count==1&&c.maximum_us==66000);
 c.Note(240000000,0,false);
 c.Note(300000000,9,true);
 assert(c.other==1&&c.missing==0&&c.interval_count==1);
 c.Note(600000000,10,true);
 assert(c.Quantile(100)==250&&c.maximum_us==300000);
 c.Note(650000000,1,true);
 assert(c.discontinuities==1);
 assert(c.Ready(10140000000ull));
 std::cout<<"cadence counters: duplicates, skips, window boundary, fallback, reset, overflow OK\n";
}
