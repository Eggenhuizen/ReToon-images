# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import run
s=(Path(__file__).parent/'../../toon-boiler/src/toon-boilerd.c').read_text()
a=s.index('\twhile (!stop) {',s.index('int main('));b=s.index('\n\t\tif (!link_ok)',a)
head=r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <poll.h>
#define FRAME 8
#define CHECK_S 30
#define ESP_RETRY_S 5
#define CONTROL_S 10
#define KEEPALIVE_S 60
static bool stop,esp_mode,cmd_seen;static int clock_ms,readable,calls,messages;
static int now_ms(void){return clock_ms;}static int bus_fd(void){return 1;}static int esp_fd(void){return -1;}
static bool esp_connected(void){return false;}static int esp_poll(void){return 0;}static int esp_tick(void){return 0;}static void esp_lost(void){}
static void bus_poll(void){messages++;cmd_seen=true;clock_ms+=100;if(clock_ms>=60000)stop=true;}
static bool control(void){calls++;return false;}static void write_state(void){}
static int fake_poll(struct pollfd*p,nfds_t n,int wait){(void)n;(void)wait;if(!readable){clock_ms+=100;if(clock_ms>=60000)stop=true;}p[0].revents=readable?POLLIN:0;return readable;}
#define poll fake_poll
static void simulate(int traffic){int next_check=0,next_control=0,next_idle=0,wait=190;readable=traffic;stop=false;clock_ms=0;calls=messages=0;
"""
tail=r"""
 assert(calls>=6);assert(next_check==0);printf("ok: backlog=%d, control calls=%d, maintenance deadline preserved\n",traffic,calls);
}
int main(void){simulate(0);simulate(1);return 0;}
"""
run(head+s[a:b]+'\n}\n'+tail)
