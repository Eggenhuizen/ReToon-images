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
#include <cjson/cJSON.h>
"""+h[a:b]+s[s.index('static struct entity *entities;'):s.index('static struct bind *binds;')]+r"""
struct bind{struct entity *e;struct bind *next;};static struct bind *binds;
static char extra[16][96];static int nextra;static char (*app_ids)[96];static int napp_ids;
"""
test=r"""
int main(void){
 const char *a="sensor.first",*b="sensor.second",*shared="sensor.card",*other="sensor.other";
 struct bind card={.e=ent_get(shared)};binds=&card;card.e->wanted=true;
 snprintf(extra[0],96,"sensor.extra");nextra=1;ent_get(extra[0])->wanted=true;
 assert(ent_want_apps(&a,1)&&ent_find(a)->wanted);
 assert(ent_want_apps(&b,1)&&!ent_find(a)->wanted&&ent_find(b)->wanted);
 assert(ent_find(shared)->wanted&&ent_find(extra[0])->wanted);
 assert(!ent_want_apps(&b,1));
 const char *both[]={b,other};assert(ent_want_apps(both,2));
 assert(ent_want_apps(&other,1)&&!ent_find(b)->wanted&&ent_find(other)->wanted);
 assert(ent_want_apps(NULL,0)&&!ent_find(other)->wanted&&ent_find(shared)->wanted);
 assert(!ent_want_apps(NULL,0));
 while(entities){struct entity*e=entities;entities=e->next;cJSON_Delete(e->attr);free(e);}free(app_ids);
 puts("ok: removed/replaced app entities, shared cards, thermostat extras, unchanged union");
}
"""
run(head+function(s,'ent_find')+function(s,'ent_get')+function(s,'ent_want_apps')+test,['-lcjson'])
