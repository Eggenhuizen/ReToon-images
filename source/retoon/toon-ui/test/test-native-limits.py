# SPDX-License-Identifier: GPL-2.0-or-later
import os
from pathlib import Path
from test_support import function,run
s=(Path(__file__).parent/'../src/apps.c').read_text();q=Path(os.environ['QUICKJS_DIR'])
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <pthread.h>
#include <stdatomic.h>
#include "quickjs.h"
#define LV_MIN(a,b) ((a)<(b)?(a):(b))
#define MAX_BODY (4u<<20)
#define APP_MAX_REQUESTS 4u
#define ALL_MAX_REQUESTS 16u
#define APP_BUFFER_BUDGET (8u<<20)
#define ALL_BUFFER_BUDGET (16u<<20)
#define PICTURE_CACHE_BUDGET (16u<<20)
#define SCREEN_W 1024
struct app{JSRuntime*rt;JSContext*ctx;size_t buffer_bytes;};static struct app app,other;
static struct app*app_of(JSContext*ctx){(void)ctx;return &app;}
static uint32_t now_ms(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint32_t)(t.tv_sec*1000u+t.tv_nsec/1000000);}
static bool call(struct app*a,JSValueConst f,int n,const JSValueConst*v,const char*what){(void)what;JSValue out=JS_Call(a->ctx,f,JS_UNDEFINED,n,v);bool ok=!JS_IsException(out);JS_FreeValue(a->ctx,out);return ok;}
struct request{struct app*a;char*buf,*body;size_t len,capacity,body_bytes;bool done;struct request*next;};static struct request*requests;static size_t buffer_bytes;
static bool fail_alloc;
static void*resize(void*p,size_t n){return fail_alloc?NULL:realloc(p,n);}
struct gif_frames{int n,w,h;};
typedef struct{struct{uint32_t stride,h;}header;}lv_draw_buf_t;
struct pic{lv_draw_buf_t*buf;struct gif_frames anim,anim_new;bool failed,decoding;uint32_t got;uint8_t*wait_data;size_t wait_len;char err[80];uint8_t*px;int pw,ph;struct pic*next;};static struct pic*pics;
struct pic_job{struct pic*p;uint8_t*data;size_t len;int sw,sh,dw,dh;uint8_t*out;struct gif_frames anim;};
static pthread_mutex_t pic_lock=PTHREAD_MUTEX_INITIALIZER;static unsigned decode_jobs;static atomic_bool go;
static void gif_free(struct gif_frames*g){memset(g,0,sizeof(*g));}
static const char*pic_decode(struct pic_job*j){while(!go)usleep(1000);j->dw=j->dh=2;j->out=calloc(4,4);return j->out?NULL:"memory";}
"""
timers=s[s.index('struct timer {'):s.index('static JSValue add_timer')]
parts=timers+function(s,'add_timer')+function(s,'js_set_timeout')+function(s,'js_clear_timer')+function(s,'timers_poll')
parts+='#define realloc resize\n'+function(s,'request_reserve')+'\n#undef realloc\n'
parts+=function(s,'request_slot')+function(s,'on_data')+function(s,'request_release_buffers')
parts+=function(s,'picture_cache_bytes')+function(s,'picture_cache_room')+function(s,'pic_thread')+function(s,'decode_max')+function(s,'pic_decode_start')
test=r"""
int main(void){
 app.rt=JS_NewRuntime();app.ctx=JS_NewContext(app.rt);assert(app.ctx);JS_SetMemoryLimit(app.rt,24u<<20);
 JSValue g=JS_GetGlobalObject(app.ctx);JS_SetPropertyStr(app.ctx,g,"setTimeout",JS_NewCFunction(app.ctx,js_set_timeout,"setTimeout",2));JS_SetPropertyStr(app.ctx,g,"clearTimeout",JS_NewCFunction(app.ctx,js_clear_timer,"clearTimeout",1));
 const char*code="const ids=[];let caught=false;try{for(let i=0;i<100000;i++)ids.push(setTimeout(()=>{},3600000));}catch(e){caught=e instanceof RangeError;}ids.forEach(clearTimeout);caught && ids.length===64";
 JSValue result=JS_Eval(app.ctx,code,strlen(code),"test",JS_EVAL_TYPE_GLOBAL);assert(JS_ToBool(app.ctx,result)==1);JS_FreeValue(app.ctx,result);
 size_t count=0;for(struct timer*t=timers;t;t=t->next)count++;assert(count==64);
 code="let limited=false;try{for(let i=0;i<100000;i++){const t=setTimeout(()=>{},1);clearTimeout(t);}}catch(e){limited=e instanceof RangeError}limited";
 result=JS_Eval(app.ctx,code,strlen(code),"test",JS_EVAL_TYPE_GLOBAL);assert(JS_ToBool(app.ctx,result)==1);JS_FreeValue(app.ctx,result);timers_poll();assert(!timers);
 code="let recycled=0;for(let i=0;i<64;i++)setTimeout(()=>{setTimeout(()=>{},3600000);recycled++;},0);";
 result=JS_Eval(app.ctx,code,strlen(code),"test",JS_EVAL_TYPE_GLOBAL);assert(!JS_IsException(result));JS_FreeValue(app.ctx,result);timers_poll();
 count=0;for(struct timer*t=timers;t;t=t->next){count++;t->id=0;}assert(count==64);timers_poll();assert(!timers);
 struct request req[5]={0};for(int i=0;i<4;i++){req[i].a=i<2?&app:&other;assert(request_reserve(&req[i],MAX_BODY));}
 assert(buffer_bytes==ALL_BUFFER_BUDGET&&app.buffer_bytes==APP_BUFFER_BUDGET);req[4].a=&app;assert(!request_reserve(&req[4],1));
 assert(on_data("test",1,4,&req[0])==4&&!memcmp(req[0].buf,"test",4));request_release_buffers(&req[0]);
 assert(request_reserve(&req[4],1));size_t cap=req[4].capacity;char*old=req[4].buf;fail_alloc=true;assert(!request_reserve(&req[4],cap+1)&&req[4].buf==old&&req[4].capacity==cap);fail_alloc=false;
 for(int i=1;i<5;i++)request_release_buffers(&req[i]);
 assert(!buffer_bytes&&!app.buffer_bytes&&!other.buffer_bytes);
 struct request slots[16]={0};for(int i=0;i<16;i++){slots[i].a=i<4?&app:&other;slots[i].next=requests;requests=&slots[i];}
 assert(!request_slot(&app)&&!request_slot(NULL));slots[0].done=true;assert(request_slot(&app));requests=NULL;
 lv_draw_buf_t buf={.header={4096,1024}};struct pic cached={.buf=&buf,.anim={8,512,512}};pics=&cached;
 assert(picture_cache_bytes()==12u*1024*1024&&picture_cache_room(NULL,4u<<20)&&!picture_cache_room(NULL,(4u<<20)+1));assert(picture_cache_room(&cached,12u<<20));pics=NULL;
 struct pic pictures[3]={0};atomic_init(&go,false);
 for(int i=0;i<3;i++)pic_decode_start(&pictures[i],calloc(1,4),4);
 assert(!pictures[2].failed&&pictures[2].decoding&&pictures[2].wait_data);go=true;
 for(int i=0;i<3000;i++){pthread_mutex_lock(&pic_lock);unsigned active=decode_jobs;pthread_mutex_unlock(&pic_lock);if(!active)break;usleep(1000);}
 pthread_mutex_lock(&pic_lock);assert(!decode_jobs);pthread_mutex_unlock(&pic_lock);usleep(10000);
 assert(pictures[0].px&&pictures[1].px);free(pictures[0].px);free(pictures[1].px);free(pictures[2].wait_data);
 JS_FreeValue(app.ctx,g);JS_FreeContext(app.ctx);JS_FreeRuntime(app.rt);
 puts("ok: timer/cancel quotas, transfer budgets, slot release, OOM, image cache and decoder concurrency");
}
"""
os.environ['CFLAGS']=os.environ.get('CFLAGS','')+' -I'+str(q)
run(head+parts+test,[str(q/'libquickjs.a'),'-lm','-ldl','-lpthread'])
