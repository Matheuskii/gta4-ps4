#include "libavcodec/avcodec.h"
#include "libavcodec/fft.h"
#include "libavutil/log.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <assert.h>
static FFTContext *active[16];
static unsigned count, twiddles, frees;
static FILE *out_file;
static uint64_t hash=14695981039346656037ull;
static uint32_t rng=0xa42c19u;
static unsigned rnd(void){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
static void digest(const void *p,size_t n){if(out_file)assert(fwrite(p,1,n,out_file)==n);const unsigned char *b=p;for(size_t i=0;i<n;i++){hash^=b[i];hash*=1099511628211ull;}}
int __real_ff_mdct_init(FFTContext*,int,int,double);
void __real_ff_mdct_end(FFTContext*);
int __wrap_ff_mdct_init(FFTContext *s,int bits,int inv,double scale){
 assert(count<16);
 active[count++]=s;twiddles+=1u<<(bits-1);
 return __real_ff_mdct_init(s,bits,inv,scale);
}
void __wrap_ff_mdct_end(FFTContext *s){frees++;__real_ff_mdct_end(s);}
long orbis_sysconf(int name){(void)name;return 4;}
static uint64_t now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static AVCodecContext *open_decoder(AVCodec *c,int rate,int channels){
 AVCodecContext *x=avcodec_alloc_context3(c);assert(x);x->sample_rate=rate;x->channels=channels;
 count=twiddles=frees=0;assert(avcodec_open2(x,c,0)==0);return x;
}
int main(int argc,char **argv){
 assert(argc==3);unsigned expected=atoi(argv[1]);out_file=fopen(argv[2],"wb");assert(out_file);
 avcodec_register_all();av_log_set_level(AV_LOG_QUIET);
 AVCodec *c=avcodec_find_decoder(AV_CODEC_ID_XMAFRAMES);assert(c);
 int rates[]={24000,32000,44100,48000};
 unsigned cases=0;
 _Alignas(32) float input[512],output[512];
 for(int rate=0;rate<4;rate++)for(int ch=1;ch<=2;ch++)for(int repeat=0;repeat<16;repeat++){
  AVCodecContext *x=open_decoder(c,rates[rate],ch);assert(count==expected);
  assert(twiddles==(expected==8?16320:960));
  for(unsigned i=0;i<4;i++){
   FFTContext *s=active[i];unsigned n=64u<<i;
   assert(s->mdct_size==(int)n*2&&s->imdct_half&&s->tcos);
   digest(s->tcos,n*sizeof(float));
   for(int v=0;v<32;v++){
    for(unsigned j=0;j<n;j++)input[j]=(float)((int)(rnd()%65537)-32768)/32768.0f;
    memset(output,0,sizeof(output));s->imdct_half(s,output,input);digest(output,n*sizeof(float));cases++;
   }
  }
  avcodec_free_context(&x);assert(!x);assert(frees==8);
 }
 assert(fclose(out_file)==0);out_file=NULL;
 printf("transform-cases=%u digest=%016llx contexts=%u table-floats=%u\n",cases,(unsigned long long)hash,expected,expected==8?16320:960);
 // Warmed repeated open/free benchmark, same actual Orbis objects linked with host libc.
 for(int run=0;run<3;run++){
  uint64_t t=now();
  for(int i=0;i<800;i++){AVCodecContext *x=open_decoder(c,rates[i%4],1+(i/4)%2);assert(count==expected);avcodec_free_context(&x);}
  printf("open-close-run=%d total-us=%llu\n",run,(unsigned long long)((now()-t)/1000));
 }
 return 0;
}
