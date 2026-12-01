# SPDX-License-Identifier: GPL-2.0-or-later
"""Set QUICKJS_DIR to the QuickJS 2024-01-13 build used by ReToon."""
import os
from pathlib import Path
from test_support import function, run
s=(Path(__file__).parent / "../src/apps.c").read_text()
quickjs=Path(os.environ["QUICKJS_DIR"])
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <cjson/cJSON.h>
#include "quickjs.h"
"""
test=r"""
static JSValue original(JSContext *ctx,cJSON *v) {
    char *text=cJSON_PrintUnformatted(v);assert(text);
    JSValue out=JS_ParseJSON(ctx,text,strlen(text),"<baseline>");free(text);return out;
}
static char *json(JSContext *ctx,JSValue v) {
    assert(!JS_IsException(v));JSValue text=JS_JSONStringify(ctx,v,JS_UNDEFINED,JS_UNDEFINED);
    const char *p=JS_ToCString(ctx,text);assert(p);char *copy=strdup(p);
    JS_FreeCString(ctx,p);JS_FreeValue(ctx,text);return copy;
}
static double seconds(void) {struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec/1e9;}
int main(void) {
    JSRuntime *rt=JS_NewRuntime();assert(rt);JSContext *ctx=JS_NewContext(rt);assert(ctx);
    const char *fixtures[]={"{}","[]","null","true","false","1.2345678901234567","-0","1e100",
        "{\"a\":1,\"a\":2,\"nested\":{\"list\":[true,false,null,\"\\u2603\"]},\"__proto__\":{\"polluted\":true}}"};
    for(size_t i=0;i<sizeof(fixtures)/sizeof(*fixtures);i++) {
        cJSON *v=cJSON_Parse(fixtures[i]);assert(v);
        JSValue a=original(ctx,v),b=attributes_value(ctx,v);char *x=json(ctx,a),*y=json(ctx,b);
        assert(!strcmp(x,y));free(x);free(y);JS_FreeValue(ctx,a);JS_FreeValue(ctx,b);cJSON_Delete(v);
    }
    cJSON *v=cJSON_Parse("{\"nested\":{\"list\":[1]},\"__proto__\":{\"x\":1}}");assert(v);
    JSValue global=JS_GetGlobalObject(ctx);
    JS_SetPropertyStr(ctx,global,"a",attributes_value(ctx,v));JS_SetPropertyStr(ctx,global,"b",attributes_value(ctx,v));
    const char *check="a.nested.list[0]=99; a.__proto__.x=4; b.nested.list[0]===1 && b.__proto__.x===1 && Object.getPrototypeOf(a)===Object.prototype && !({}).x";
    JSValue ok=JS_Eval(ctx,check,strlen(check),"<isolation>",JS_EVAL_TYPE_GLOBAL);assert(JS_ToBool(ctx,ok)==1);JS_FreeValue(ctx,ok);
    cJSON_Delete(v);
    v=cJSON_CreateObject();for(int i=0;i<80;i++){char key[24];snprintf(key,sizeof(key),"attribute_%d",i);cJSON_AddStringToObject(v,key,"weather metadata and units");}
    double start=seconds();for(int i=0;i<3000;i++)JS_FreeValue(ctx,original(ctx,v));double before=seconds()-start;
    start=seconds();for(int i=0;i<3000;i++)JS_FreeValue(ctx,attributes_value(ctx,v));double after=seconds()-start;
    printf("benchmark: JSON roundtrip %.3fs, direct copy %.3fs (%.2fx)\n",before,after,before/after);
    JSMemoryUsage usage;JS_ComputeMemoryUsage(rt,&usage);JS_SetMemoryLimit(rt,usage.memory_used_size+512);
    JSValue oom=attributes_value(ctx,v);assert(JS_IsException(oom));JS_SetMemoryLimit(rt,24u<<20);
    JS_FreeValue(ctx,JS_GetException(ctx));cJSON_Delete(v);
    JS_FreeValue(ctx,global);JS_FreeContext(ctx);JS_FreeRuntime(rt);
    puts("ok: values, duplicate keys, proto safety, independent nested copies, allocation failure");
}
"""
os.environ["CFLAGS"]=os.environ.get("CFLAGS","")+" -I"+str(quickjs)
run(head+function(s,"attributes_value")+test,[str(quickjs/"libquickjs.a"),"-lcjson","-lm","-ldl","-lpthread"])
