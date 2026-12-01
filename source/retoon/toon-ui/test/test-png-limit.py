# SPDX-License-Identifier: GPL-2.0-or-later
"""LVGL_DIR points to the same LVGL source/config used by Buildroot."""
import os
from pathlib import Path
from test_support import function, run
s=(Path(__file__).parent / "../src/apps.c").read_text()
lvgl=Path(os.environ["LVGL_DIR"])
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "src/libs/lodepng/lodepng.h"
#define PIC_MAX_PIXELS (4096 * 4096)
static unsigned allocations;
void *lv_malloc(size_t n) {allocations++;return malloc(n);}
void *lv_realloc(void *p,size_t n) {allocations++;return realloc(p,n);}
void lv_free(void *p) {free(p);}
"""
test=r"""
static void be32(uint8_t *p,uint32_t v) {p[0]=v>>24;p[1]=v>>16;p[2]=v>>8;p[3]=v;}
static void header(uint8_t *p,unsigned w,unsigned h) {
    static const uint8_t base[33]={137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82};
    memcpy(p,base,33);be32(p+16,w);be32(p+20,h);p[24]=8;p[25]=6;
    be32(p+29,lodepng_crc32(p+12,17));
}
int main(void) {
    uint8_t png[33];
    header(png,1,1);assert(png_size_ok(png,sizeof(png)));
    header(png,4096,4096);assert(png_size_ok(png,sizeof(png)));
    header(png,4096,4097);assert(!png_size_ok(png,sizeof(png)));
    header(png,100000,100000);assert(!png_size_ok(png,sizeof(png)));
    header(png,0,1);assert(!png_size_ok(png,sizeof(png)));
    header(png,1,1);assert(!png_size_ok(png,12));
    png[29]^=1;assert(!png_size_ok(png,sizeof(png)));
    assert(!allocations);puts("ok: PNG limit, huge/zero/truncated/bad-CRC header rejected before pixel allocation");
}
"""
os.environ["CFLAGS"]=os.environ.get("CFLAGS","")+" -ffunction-sections -fdata-sections -DLV_CONF_INCLUDE_SIMPLE -I"+str(lvgl)
run(head+function(s,"png_size_ok")+test,[str(lvgl/"src/libs/lodepng/lodepng.c"),"-Wl,--gc-sections"])
