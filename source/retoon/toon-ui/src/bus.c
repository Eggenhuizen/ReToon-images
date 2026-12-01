// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * toon-ui: the connection to the Toon's own MQTT broker (mosquitto on
 * 127.0.0.1, see toon-hub's S41toon-broker), for the apps' retoon.publish
 * and retoon.subscribe. It is made the first time an app uses one of them.
 *
 * The connection lives in its own thread, like the one in mqtt.c; what
 * arrives is queued and handed out in the main loop by appbus_poll().
 */
#include <mosquitto.h>
#include <pthread.h>
#include <unistd.h>
#include "ui.h"

#define BUS_HOST	"127.0.0.1"
#define BUS_PORT	1883
#define MAX_PAYLOAD	(256 * 1024)

struct sub {
	char *pattern;
	int refs;
	struct sub *next;
};

/* An emergency limit only: on connecting, the broker sends every retained
   message at once (all discovery configs of a large Zigbee2MQTT set-up),
   and a retained message that is dropped does not come again. */
#define QUEUE_MAX_BYTES (16u * 1024u * 1024u)
#define QUEUE_MAX_ITEMS 8192u
#define QUEUE_POLL_ITEMS 32u

struct item {
	int kind;			/* 0 message, 1 connected */
	char *topic, *payload;
	size_t len, bytes;
	bool retained;
	struct item *next;
};

static struct mosquitto *m;
static struct sub *subs;
static struct item *q_head, **q_tail = &q_head;
static pthread_mutex_t q_lock = PTHREAD_MUTEX_INITIALIZER;
static size_t q_bytes, q_count, q_dropped;
static volatile bool online;

static void push(int kind, const struct mosquitto_message *msg)
{
	const char *topic = msg ? msg->topic : NULL;
	const void *payload = msg ? msg->payload : NULL;
	size_t len = msg ? (size_t)msg->payloadlen : 0;
	struct item *i = calloc(1, sizeof(*i));

	if (!i)
		return;
	i->kind = kind;
	i->retained = msg && msg->retain;
	i->bytes = sizeof(*i);
	if (topic) {
		i->topic = strdup(topic);
		i->payload = malloc(len + 1);
		if (!i->topic || !i->payload) {
			free(i->topic);
			free(i->payload);
			free(i);
			return;
		}
		if (len)
			memcpy(i->payload, payload, len);
		i->payload[len] = 0;
		i->len = len;
		i->bytes += strlen(topic) + 1 + len + 1;
	}
	pthread_mutex_lock(&q_lock);
	/* Preserve message order. Under overload discard new data, not commands
	   selectively. Connection notices must still get through to resubscribe. */
	while (kind && q_head &&
		   (q_count >= QUEUE_MAX_ITEMS || i->bytes > QUEUE_MAX_BYTES - q_bytes)) {
		struct item *old = q_head;
		q_head = old->next;
		if (!q_head)
			q_tail = &q_head;
		q_count--;
		q_bytes -= old->bytes;
		q_dropped++;
		free(old->topic);
		free(old->payload);
		free(old);
	}
	if (q_count >= QUEUE_MAX_ITEMS || i->bytes > QUEUE_MAX_BYTES - q_bytes) {
		q_dropped++;
		pthread_mutex_unlock(&q_lock);
		free(i->topic);
		free(i->payload);
		free(i);
		return;
	}
	*q_tail = i;
	q_tail = &i->next;
	q_count++;
	q_bytes += i->bytes;
	pthread_mutex_unlock(&q_lock);
}

/* Leave the rest queued for the next screen round instead of draining a burst. */
static struct item *take_items(void)
{
	struct item *head, **tail = &head;
	static uint32_t warned;
	size_t dropped = 0;

	pthread_mutex_lock(&q_lock);
	head = q_head;
	for (unsigned n = 0; *tail && n < QUEUE_POLL_ITEMS; n++) {
		q_bytes -= (*tail)->bytes;
		q_count--;
		tail = &(*tail)->next;
	}
	q_head = *tail;
	*tail = NULL;
	if (!q_head)
		q_tail = &q_head;
	if (q_dropped && now_ms() - warned >= 1000) {
		dropped = q_dropped;
		q_dropped = 0;
		warned = now_ms();
	}
	pthread_mutex_unlock(&q_lock);
	if (dropped)
		fprintf(stderr, "app MQTT: dropped %zu messages: input queue full\n", dropped);
	return head;
}

static void cb_connect(struct mosquitto *mo, void *arg, int rc)
{
	if (!rc) {
		online = true;
		push(1, NULL);
	}
}

static void cb_disconnect(struct mosquitto *mo, void *arg, int rc)
{
	online = false;
}

static void cb_message(struct mosquitto *mo, void *arg, const struct mosquitto_message *msg)
{
	if (msg->payloadlen <= MAX_PAYLOAD)
		push(0, msg);
}

static void *run(void *arg)
{
	for (;;) {
		if (!mosquitto_connect(m, BUS_HOST, BUS_PORT, 60))
			while (!mosquitto_loop(m, 1000, 1))
				;
		online = false;
		sleep(2);
	}
	return NULL;
}

/* the connection, made on first use; false if it cannot be made */
static bool start(void)
{
	static bool tried;
	char id[96] = "toon-ui-apps-";
	pthread_t th;

	if (m)
		return true;
	if (tried)
		return false;
	tried = true;
	mosquitto_lib_init();
	gethostname(id + 13, sizeof(id) - 14);
	m = mosquitto_new(id, true, NULL);
	if (!m)
		return false;
	mosquitto_threaded_set(m, true);
	mosquitto_connect_callback_set(m, cb_connect);
	mosquitto_disconnect_callback_set(m, cb_disconnect);
	mosquitto_message_callback_set(m, cb_message);
	if (pthread_create(&th, NULL, run, NULL)) {
		mosquitto_destroy(m);
		m = NULL;
		return false;
	}
	pthread_detach(th);
	return true;
}

bool appbus_publish(const char *topic, const void *payload, size_t len, bool retain)
{
	if (!start() || !online)
		return false;
	return mosquitto_publish(m, NULL, topic, (int)len, payload, 0, retain) == MOSQ_ERR_SUCCESS;
}

void appbus_subscribe(const char *pattern)
{
	struct sub *s;

	if (!start())
		return;
	for (s = subs; s; s = s->next)
		if (!strcmp(s->pattern, pattern)) {
			/* asked again: the broker sends the kept messages again, so a
			   second app gets the current state too */
			s->refs++;
			if (online)
				mosquitto_subscribe(m, NULL, pattern, 0);
			return;
		}
	s = calloc(1, sizeof(*s));
	s->pattern = strdup(pattern);
	s->refs = 1;
	s->next = subs;
	subs = s;
	if (online)
		mosquitto_subscribe(m, NULL, pattern, 0);
}

void appbus_unsubscribe(const char *pattern)
{
	for (struct sub **p = &subs; *p; p = &(*p)->next) {
		struct sub *s = *p;

		if (strcmp(s->pattern, pattern))
			continue;
		if (--s->refs > 0)
			return;
		*p = s->next;
		if (m && online)
			mosquitto_unsubscribe(m, NULL, s->pattern);
		free(s->pattern);
		free(s);
		return;
	}
}

bool appbus_online(void)
{
	return online;
}

/* what arrived, to cb; in the main loop */
void appbus_poll(appbus_cb cb)
{
	struct item *i, *next;

	if (!m)
		return;
	i = take_items();
	for (; i; i = next) {
		next = i->next;
		if (i->kind == 1) {
			/* (again) connected: the broker forgot the subscriptions */
			for (struct sub *s = subs; s; s = s->next)
				mosquitto_subscribe(m, NULL, s->pattern, 0);
		} else {
			cb(i->topic, i->payload, i->len, i->retained);
		}
		free(i->topic);
		free(i->payload);
		free(i);
	}
}
