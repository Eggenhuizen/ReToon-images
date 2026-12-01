# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function,run
s=(Path(__file__).parent/'../../toon-bus/src/toonbus.c').read_text()
a=s.index('struct watch {');b=s.index('static struct mosquitto *m;')
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include <time.h>
#include <poll.h>
#include <mosquitto.h>
#define COMMAND_MAX_BYTES (64u<<10)
#define COMMAND_QUEUE_BYTES (1u<<20)
#define COMMAND_QUEUE_ITEMS 256u
#define COMMAND_BATCH 16u
typedef void(*bus_fn)(const char*,const char*);
"""+s[a:b]+r"""
static struct watch*watches;static struct on*ons;static struct item*q_head,*q_tail;static size_t q_count,q_bytes,q_dropped;
static pthread_mutex_t mu=PTHREAD_MUTEX_INITIALIZER;static int pipe_fd[2];
static void topic_of(char*t,size_t n,const char*name){snprintf(t,n,"retoon/%s",name);}
"""
test=r"""
static unsigned seen;
static void callback(const char*t,const char*p){assert(!strcmp(t,"review/test"));assert(strtoul(p,NULL,10)==seen++);}
static void send_test(const char*p,int n){struct mosquitto_message msg={.topic="review/test",.payload=(void*)p,.payloadlen=n};on_message(NULL,NULL,&msg);}
int main(void){
 assert(!pipe(pipe_fd));fcntl(pipe_fd[0],F_SETFL,O_NONBLOCK);fcntl(pipe_fd[1],F_SETFL,O_NONBLOCK);
 struct on listener={.topic="review/test",.fn=callback};ons=&listener;
 char p[32];for(unsigned i=0;i<COMMAND_QUEUE_ITEMS;i++){snprintf(p,32,"%u",i);send_test(p,strlen(p));}
 assert(q_count==COMMAND_QUEUE_ITEMS);send_test("9999",4);assert(q_count==COMMAND_QUEUE_ITEMS&&q_dropped==1);
 bus_poll();assert(seen==COMMAND_BATCH&&q_count==COMMAND_QUEUE_ITEMS-COMMAND_BATCH);
 struct pollfd fd={.fd=pipe_fd[0],.events=POLLIN};assert(poll(&fd,1,0)==1);
 while(q_count)bus_poll();
 assert(seen==COMMAND_QUEUE_ITEMS&&!q_bytes);
 char *big=calloc(1,COMMAND_MAX_BYTES+1);send_test(big,COMMAND_MAX_BYTES+1);assert(!q_count);free(big);
 close(pipe_fd[0]);close(pipe_fd[1]);puts("ok: finite batches, wakeup, FIFO and queue/payload limits");
}
"""
run(head+function(s,'on_message')+function(s,'bus_poll')+test,['-lmosquitto','-lpthread'])
