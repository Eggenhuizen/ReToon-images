# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from test_support import function, run
s = (Path(__file__).parent / "../src/ha.c").read_text()
structs = s[s.index("struct pending {"):s.index("const char *ha_error")]
# Includes pending_expire and its actual globals, not a second implementation.
head = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <cjson/cJSON.h>
typedef void (*ha_cb)(cJSON *, void *);
#define REQUEST_TIMEOUT_MS 60000u
#define H_READY 1
static int st = H_READY, next_id = 1;
static uint32_t clock_ms;
static uint32_t now_ms(void) { return clock_ms; }
static void send_json(cJSON *o) { cJSON_Delete(o); }
"""
test = r"""
static int calls;
static void success(cJSON *v,void *u) { (void)u;assert(cJSON_IsNumber(v) && v->valueint==42);calls++; }
static void answer(cJSON *v, void *u) { assert(!v); ++calls; if (u) assert(ha_request(cJSON_CreateObject(), answer, NULL)); }
int main(void) {
    clock_ms = 100;
    assert(ha_request(cJSON_CreateObject(), answer, (void *)1));
    assert(pending->until == 60100);
    pending_expire(60099); assert(calls == 0);
    clock_ms = 60100; pending_expire(clock_ms);
    assert(calls == 1 && pending && pending->until == 120100);
    assert(strstr(err, "60 seconds"));
    pending_expire(clock_ms); assert(calls == 1);
    pending_expire(120100); assert(calls == 2 && !pending);
    clock_ms = UINT32_MAX - 100;
    assert(ha_request(cJSON_CreateObject(), answer, NULL));
    pending_expire(clock_ms + 59999u); assert(calls == 2);
    pending_expire(clock_ms + 60000u); assert(calls == 3 && !pending);
    cJSON *late=cJSON_Parse("{\"id\":1,\"success\":true,\"result\":42}");
    on_result(late);cJSON_Delete(late);assert(calls==3 && !pending);
    clock_ms=100;assert(ha_request(cJSON_CreateObject(),success,NULL));
    cJSON *reply=cJSON_CreateObject();cJSON_AddNumberToObject(reply,"id",pending->id);
    cJSON_AddTrueToObject(reply,"success");cJSON_AddNumberToObject(reply,"result",42);
    on_result(reply);cJSON_Delete(reply);assert(calls==4 && !pending);
    st = 0; assert(!ha_request(cJSON_CreateObject(), answer, NULL));
    assert(!pending); puts("ok: request deadline, callback reentry, clock wrap, offline request");
}
"""
run(head + structs + "\n" + function(s, "ha_request") + function(s, "on_result") + test, ["-lcjson"])
