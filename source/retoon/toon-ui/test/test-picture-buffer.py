# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function,run
s=(Path(__file__).parent/'../src/apps.c').read_text()
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LV_COLOR_FORMAT_ARGB8888 1
struct header{uint32_t w,h,cf,stride;};typedef struct{struct header header;uint8_t *data;}lv_draw_buf_t;
struct pic_use{void*o;struct pic_use*next;};struct pic{lv_draw_buf_t*buf;struct pic_use*uses;};
static int allocated,destroyed,invalidated,dropped;static bool fail;
static lv_draw_buf_t *lv_draw_buf_create(int w,int h,int cf,int stride){(void)stride;if(fail)return NULL;lv_draw_buf_t*b=calloc(1,sizeof(*b));assert(b);b->header=(struct header){w,h,cf,(uint32_t)w*4+8};b->data=calloc(h,b->header.stride);assert(b->data);allocated++;return b;}
static void lv_draw_buf_destroy(lv_draw_buf_t*b){free(b->data);free(b);destroyed++;}
static void lv_image_cache_drop(lv_draw_buf_t*b){assert(b);dropped++;}
static void pic_show(struct pic_use*u,lv_draw_buf_t*b){assert(u&&b);}
static void lv_obj_invalidate(void*o){(void)o;invalidated++;}
"""
test=r"""
int main(void){
 uint8_t px[16*16*4];struct pic_use use={0};struct pic p={.uses=&use};
 memset(px,17,sizeof(px));pic_set(&p,px,16,16);assert(allocated==1&&p.buf->data[0]==17);
 lv_draw_buf_t*first=p.buf;
 for(int i=0;i<500;i++){memset(px,i%255,sizeof(px));pic_set(&p,px,16,16);assert(p.buf==first&&p.buf->data[0]==i%255);}
 assert(allocated==1&&destroyed==0&&invalidated==501&&dropped==500);
 pic_set(&p,px,8,8);assert(allocated==2&&destroyed==1&&p.buf!=first);
 first=p.buf;fail=true;pic_set(&p,px,16,16);assert(p.buf==first&&destroyed==1);
 lv_draw_buf_destroy(p.buf);puts("ok: 500 same-size frames reuse one buffer, padded stride, resize and allocation failure");
}
"""
run(head+function(s,'pic_set')+test)
