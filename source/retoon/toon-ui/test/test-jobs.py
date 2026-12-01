# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import run
s = (Path(__file__).parent / "../src/util.c").read_text()
head = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
typedef void (*job_cb)(int, char *, void *);
static uint32_t clock_ms;
static uint32_t now_ms(void) { return clock_ms; }
"""
test = r"""
static int completed, status; static size_t length;
static void done(int code, char *out, void *u) { (void)u; completed++; status=code;length=strlen(out); }
static void drain(void) { for (int i=0;jobs && i<3000;i++) {jobs_poll();usleep(1000);} assert(!jobs); }
static void start(const char *command) { char *a[]={"/bin/sh","-c",(char *)command,NULL};assert(!job_run(a,done,NULL)); }
int main(void) {
    start("printf hello; exit 7"); drain(); assert(completed==1 && status==7 && length==5);
    start("exec 1>&-; sleep 60");
    for (int i=0;i<1000 && jobs->fd>=0;i++) { jobs_poll(); usleep(1000); }
    assert(jobs && jobs->fd==-1 && !jobs->exited);
    jobs_poll(); assert(jobs && completed==1); /* old code waits here for sleep */
    clock_ms=jobs->until; drain(); assert(completed==2 && status==-1);
    start("yes x"); drain(); assert(completed==3 && status==-1 && length<=JOB_MAX_OUTPUT);
    start("sleep 60"); clock_ms=jobs->until; drain(); assert(completed==4 && status==-1);
    clock_ms=UINT32_MAX-10u; start("printf wrap"); drain(); assert(status==0 && length==4);
    assert(waitpid(-1,NULL,WNOHANG)==-1 && errno==ECHILD);
    puts("ok: EOF before exit, exit status, output limit, timeout, clock wrap, reaping");
}
"""
run(head + s[s.index("#define JOB_TIMEOUT_MS"):] + test)
