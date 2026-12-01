# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function, run
s=(Path(__file__).parent / "../src/mqtt.c").read_text()
structs=s[s.index("struct conn {"):s.index("static char prefix")]
structs=structs.replace("static struct conn *cur, *retired;", "static struct conn *retired;").replace("static struct item *q_head, **q_tail = &q_head;", "static struct item *q_head;")
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <stdatomic.h>
#include <unistd.h>
"""
test=r"""
static void *worker(void *user) {
    struct conn *c=user;
    while(!c->quit)usleep(1000);
    return NULL;
}
static struct conn *retire(void) {
    struct conn *c=calloc(1,sizeof(*c));assert(c);
    atomic_init(&c->quit,false);
    assert(!pthread_create(&c->thread,NULL,worker,c));
    c->next=retired;retired=c;return c;
}
int main(void) {
    struct conn *c=retire();conn_reap();assert(retired==c && !c->joined);
    struct item message={.from=c};q_head=&message;
    c->quit=true;
    for(int i=0;i<1000 && !c->joined;i++){conn_reap();usleep(1000);}
    assert(c->joined && retired==c); /* queued pointers remain valid */
    q_head=NULL;conn_reap();assert(!retired);
    for(int i=0;i<500;i++) {
        struct conn *old=retire(); old->quit=true;
        for(int j=0;j<1000 && retired;j++){conn_reap();usleep(1000);}
        assert(!retired);
    }
    assert(!retired);puts("ok: live thread not blocked, queued references kept, 500 connections reclaimed");
}
"""
# Unused state from the real queue is harmless; no broker is started.
run(head+structs+function(s,"conn_reap")+test,["-lpthread"])
