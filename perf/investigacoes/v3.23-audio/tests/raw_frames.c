#include "libavcodec/avcodec.h"
#include "libavutil/log.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
long orbis_sysconf(int name){(void)name;return 4;}
static void put(uint8_t *b,int *pos,unsigned value,int n){
 for(int i=n-1;i>=0;i--){if((value>>i)&1)b[*pos/8]|=1<<(7-*pos%8);(*pos)++;}
}
static int packet(uint8_t *b,int ch,int size,int padding){
 memset(b,0,128);
 int start=8+padding,p=start+15,offset=0;
 put(b,&p,1,1); // fixed channel layout
 while(offset<512){
  if(offset!=384){
   if(size==512)put(b,&p,0,1);
   else {put(b,&p,1,1);put(b,&p,size==128,1);}
  }
  offset+=size;
 }
 if(ch==2)put(b,&p,0,1); // postproc transform
 put(b,&p,0,8); // DRC gain
 put(b,&p,0,1); // skip flags
 for(int block=0;block<512/size;block++){
  put(b,&p,0,1); // extended header
  put(b,&p,0,1); // reserved
  if(ch==2){put(b,&p,0,1);put(b,&p,1,1);put(b,&p,0,1);}
  for(int c=0;c<ch;c++)put(b,&p,0,1); // no transmitted coefficients
 }
 put(b,&p,0,2); // fill and trailer
 int len=p-start;
 put(b,&start,len,15);
 int end=(8-p%8)%8;
 b[0]=(padding<<5)|(end<<2);
 return (p+end)/8;
}
int main(int argc,char **argv){
 assert(argc==2);
 FILE *f=fopen(argv[1],"wb");assert(f);
 avcodec_register_all();av_log_set_level(AV_LOG_QUIET);
 AVCodec *codec=avcodec_find_decoder(AV_CODEC_ID_XMAFRAMES);assert(codec);
 int rates[]={24000,32000,44100,48000},sizes[]={128,256,512};
 unsigned frames=0;
 for(int rate=0;rate<4;rate++)for(int ch=1;ch<=2;ch++){
  AVCodecContext *c=avcodec_alloc_context3(codec);assert(c);
  c->sample_rate=rates[rate];c->channels=ch;assert(avcodec_open2(c,codec,NULL)==0);
  AVFrame *frame=av_frame_alloc();assert(frame);
  for(int i=0;i<96;i++){
   uint8_t data[128];int len=packet(data,ch,sizes[i%3],i%8);
   AVPacket p;av_init_packet(&p);p.data=data;p.size=len;
   int r=avcodec_send_packet(c,&p);assert(r==0);
   r=avcodec_receive_frame(c,frame);
   if(r!=0){fprintf(stderr,"decode error %d rate %d channels %d size %d padding %d\n",r,rates[rate],ch,sizes[i%3],i%8);return 1;}
   assert(frame->nb_samples==512);
   for(int k=0;k<ch;k++){
    const float *x=(const float*)frame->extended_data[k];
    for(int n=0;n<512;n++)assert(x[n]==0.0f);
    assert(fwrite(x,sizeof(float),512,f)==512);
   }
   av_frame_unref(frame);frames++;
  }
  av_frame_free(&frame);avcodec_free_context(&c);
 }
 assert(fclose(f)==0);printf("raw XMA synthetic valid silence frames=%u (128/256/512 blocks, 4 rates, mono/stereo, all paddings)\n",frames);
 return 0;
}
