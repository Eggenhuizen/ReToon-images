# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function,run
s=(Path(__file__).parent/'../src/ha.c').read_text();h=(Path(__file__).parent/'../src/ui.h').read_text();a=h.index('struct entity {');b=h.index('\n};',a)+3
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <cjson/cJSON.h>
"""+h[a:b]+s[s.index('static struct entity *entities;'):s.index('static struct bind *binds;')]
test=r"""
static struct entity *linear(const char *id){for(struct entity*e=entities;e;e=e->next)if(!strcmp(e->id,id))return e;return NULL;}
static double seconds(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec/1e9;}
int main(void){
 struct entity *items[1024];char key[96];
 assert(!ent_find(NULL)&&!ent_find("sensor.missing"));
 for(int i=0;i<1024;i++){snprintf(key,96,"sensor.review_%04d",i);items[i]=ent_get(key);assert(items[i]&&ent_find(key)==items[i]&&ent_get(key)==items[i]);}
 unsigned count=0;for(struct entity*e=entities;e;e=e->next)count++;assert(count==1024);
 volatile uintptr_t check=0;double start=seconds();for(int i=0;i<30000;i++)check^=(uintptr_t)linear(items[(i*37)%1024]->id);double before=seconds()-start;
 start=seconds();for(int i=0;i<30000;i++)check^=(uintptr_t)ent_find(items[(i*37)%1024]->id);double after=seconds()-start;
 printf("benchmark 30000 lookups/1024 entities: linear %.6fs indexed %.6fs\n",before,after);(void)check;
 while(entities){struct entity*e=entities;entities=e->next;cJSON_Delete(e->attr);free(e);}
 puts("ok: collisions, stable pointers, missing IDs, preserved iteration and lookup benchmark");
}
"""
run(head+function(s,'ent_find')+function(s,'ent_get')+test,['-lcjson'])
