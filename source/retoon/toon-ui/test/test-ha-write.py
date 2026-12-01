# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function, run
s = (Path(__file__).parent / "../src/ha.c").read_text()
blocks = s[s.index("#define TX_MAX_BYTES"):s.index("static void drop(")]
head = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>
#define SSL_ERROR_WANT_READ 2
#define SSL_ERROR_WANT_WRITE 3
typedef struct { int calls; const void *ptr; int len; char out[256]; size_t used; } SSL;
static SSL *ssl;
static int fd = -1;
static uint32_t clock_ms;
static uint32_t now_ms(void) { return clock_ms; }
static int SSL_write(SSL *s, const void *p, int n) {
    s->calls++;
    if (s->calls == 1) { s->ptr=p; s->len=n; return -1; }
    if (s->calls == 2) { assert(s->ptr == p && s->len == n); return -1; }
    if (s->calls == 3) assert(s->ptr == p && s->len == n);
    int take = n > 3 ? 3 : n;
    memcpy(s->out+s->used,p,take); s->used+=take; return take;
}
static int SSL_get_error(SSL *s, int n) { (void)n; return s->calls == 1 ? SSL_ERROR_WANT_READ : SSL_ERROR_WANT_WRITE; }
"""
test = r"""
int main(void) {
    int pair[2]; char buf[65536], got[64];
    assert(!socketpair(AF_UNIX, SOCK_STREAM|SOCK_NONBLOCK, 0, pair)); fd=pair[0];
    memset(buf,'x',sizeof(buf));
    while (send(fd,buf,sizeof(buf),MSG_NOSIGNAL)>0) {}
    assert(errno==EAGAIN || errno==EWOULDBLOCK);
    assert(!queue_send("one",3)); assert(!queue_send("two",3));
    assert(!tx_flush() && tx_head && tx_bytes==6);
    while (recv(pair[1],buf,sizeof(buf),0)>0) {}
    assert(!tx_flush() && !tx_head && tx_bytes==0);
    assert(recv(pair[1],got,sizeof(got),0)==6 && !memcmp(got,"onetwo",6));
    assert(queue_send(buf, TX_MAX_BYTES+1u)==-1 && !tx_head);
    for (unsigned i=0;i<TX_MAX_ITEMS;i++) assert(!queue_send("x",1));
    assert(queue_send("y",1)==-1); tx_clear(); assert(!tx_bytes && !tx_items);
    assert(!queue_send("x",1)); clock_ms=TX_STALL_MS; assert(tx_flush()==-1); tx_clear();
    close(pair[1]); assert(!queue_send("x",1)); assert(tx_flush()==-1); tx_clear();close(fd);
    SSL mock={0}; ssl=&mock; assert(!queue_send("TLS bytes",9));
    assert(!tx_flush() && tx_bytes==9); assert(!tx_flush() && tx_bytes==9);
    assert(!tx_flush() && !tx_head && mock.used==9 && !memcmp(mock.out,"TLS bytes",9));
    puts("ok: full socket, FIFO, limits, timeout, disconnect, stable TLS retries");
}
"""
run(head+blocks+function(s,"queue_send")+function(s,"tx_flush")+test)
