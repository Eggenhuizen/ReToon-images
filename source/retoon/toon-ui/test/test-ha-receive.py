# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function, run
s=(Path(__file__).parent/'../src/ha.c').read_text()
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define HA_MAX_MESSAGE (8u<<20)
static unsigned char *rx,*msg;static size_t rx_len,msg_len;static int fd=1;static bool fragmented;
static int messages,pongs;static char answer[128];static bool fail_alloc;
static int ws_send(int op,const char *p,size_t n){(void)p;(void)n;assert(op==10);pongs++;return 0;}
static void on_message(const char *p,size_t n){assert(n<sizeof(answer));memcpy(answer,p,n);answer[n]=0;messages++;}
static void *resize(void *p,size_t n){return fail_alloc?NULL:realloc(p,n);}
#define realloc resize
"""
test=r"""
#undef realloc
static int frame(const unsigned char *p,size_t n){free(rx);rx=malloc(n?n:1);memcpy(rx,p,n);rx_len=n;return parse_frames();}
static void reset(void){free(rx);free(msg);rx=msg=NULL;rx_len=msg_len=0;fragmented=false;fail_alloc=false;}
int main(void){
 unsigned char huge[]={0x81,127,0,0,0,0,255,255,255,249};assert(frame(huge,sizeof(huge))==-1);reset();
 huge[2]=1;assert(frame(huge,sizeof(huge))==-1);reset();
 unsigned char short_head[]={0x81,127};assert(!frame(short_head,2));reset();
 unsigned char text[]={0x81,2,'o','k'};assert(!frame(text,4));assert(messages==1&&!strcmp(answer,"ok"));reset();
 unsigned char first[]={1,2,'a','b'},ping[]={0x89,1,'p'},last[]={0x80,2,'c','d'};
 assert(!frame(first,4)&&fragmented);assert(!frame(ping,3)&&pongs==1);assert(!frame(last,4)&&!fragmented&&!strcmp(answer,"abcd"));reset();
 assert(frame(last,4)==-1);reset();
 unsigned char masked[]={0x81,0x80};assert(frame(masked,2)==-1);reset();
 unsigned char rsv[]={0xc1,0};assert(frame(rsv,2)==-1);reset();
 msg=malloc(1);msg_len=HA_MAX_MESSAGE-1;fragmented=true;assert(frame(last,4)==-1);reset();
 fail_alloc=true;assert(frame(text,4)==-1&&msg==NULL);reset();
 unsigned seed=1;for(int j=0;j<10000;j++){unsigned char data[32];for(int i=0;i<32;i++){seed=seed*1664525u+1013904223u;data[i]=seed>>24;}frame(data,j%32);reset();}
 puts("ok: ARM length overflow, truncation, fragments/ping, aggregate limit, OOM, malformed frames");
}
"""
run(head+function(s,'parse_frames')+test)
