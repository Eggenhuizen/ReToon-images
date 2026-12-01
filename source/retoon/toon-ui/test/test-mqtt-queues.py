# SPDX-License-Identifier: GPL-2.0-or-later
import sys
from pathlib import Path
from test_support import function, run
base = Path(__file__).parent / "../src"
for filename in ["bus.c", "mqtt.c"]:
    s=(base/filename).read_text()
    structs=s[s.index("#define QUEUE_MAX_BYTES"):s.index("static void push(")]
    # File configuration globals between queue and push are not needed by these functions.
    structs=structs[:structs.index("static size_t q_bytes")]+"static size_t q_bytes, q_count, q_dropped;\n"
    structs=structs.replace("static struct mosquitto *m;", "").replace("static struct sub *subs;", "")
    head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <mosquitto.h>
static uint32_t now_ms(void) { return 0; }
"""
    wrapper = r"""
static void data(const char *value, size_t len) {
    struct mosquitto_message m={.topic="test/state",.payload=(void *)value,.payloadlen=(int)len}; push(0,&m);
}
static void control(void) { push(1,NULL); }
""" if filename=="bus.c" else r"""
static void data(const char *value, size_t len) { push(NULL,0,"test/state",value,len); }
static void control(void) { push(NULL,1,NULL,NULL,0); }
"""
    test=r"""
static int release(struct item *i) {int n=0;while(i){struct item *next=i->next;free(i->topic);free(i->payload);free(i);i=next;n++;}return n;}
int main(void) {
    char text[32];
    for (unsigned n=0;n<QUEUE_MAX_ITEMS;n++) {snprintf(text,sizeof(text),"%u",n);data(text,strlen(text));}
    assert(q_count==QUEUE_MAX_ITEMS && q_bytes<=QUEUE_MAX_BYTES);
    data("overflow",8); assert(q_count==QUEUE_MAX_ITEMS && q_dropped==1);
    unsigned n=0;
    while(q_count) {
        struct item *batch=take_items(); unsigned batch_count=0;
        for (struct item *i=batch;i;i=i->next) { assert(strtoul(i->payload,NULL,10)==n++);batch_count++; }
        assert(batch_count<=QUEUE_POLL_ITEMS);release(batch);
    }
    assert(n==QUEUE_MAX_ITEMS && !q_bytes && q_tail==&q_head);
    for (unsigned j=0;j<QUEUE_MAX_ITEMS;j++) data("x",1);
    control(); assert(q_count==QUEUE_MAX_ITEMS && q_dropped==2);
    int notices=0;
    while(q_count) {struct item *batch=take_items();for(struct item *i=batch;i;i=i->next)notices+=i->kind!=0;release(batch);}
    assert(notices==1);
    char *large=calloc(1,256*1024);assert(large);
    for(unsigned j=0;j<30;j++)data(large,256*1024);
    assert(q_bytes<=QUEUE_MAX_BYTES && q_count<QUEUE_MAX_ITEMS);
    while(q_count) release(take_items());
    free(large); assert(!q_bytes);
    puts("ok: FIFO, byte/item limits, bounded batches, connection notice under overload");
}
"""
    # Both variants are compiled/run independently; cross-compile selects one via an env variable.
    import os
    if os.environ.get("QUEUE_SOURCE",filename)!=filename:
        continue
    if "--no-run" in sys.argv and not os.environ.get("QUEUE_SOURCE"):
        raise SystemExit("Set QUEUE_SOURCE=bus.c or mqtt.c when cross-compiling")
    run(head+structs+function(s,"push")+function(s,"take_items")+wrapper+test,["-lpthread"])
