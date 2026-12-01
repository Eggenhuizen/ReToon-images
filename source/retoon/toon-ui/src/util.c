// SPDX-License-Identifier: GPL-2.0-or-later
/* toon-ui: small helpers - key=value files, the clock, background commands */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "ui.h"

/* "retoon:<name>" is the newest retoon/<name> (bus_watch'ed in local.c) */
FILE *state_open(const char *path)
{
	if (!strncmp(path, STATE, strlen(STATE)))
		return bus_fopen(path + strlen(STATE));
	return fopen(path, "r");
}

int file_value(const char *path, const char *key, char *out, size_t len)
{
	char line[4096];
	size_t klen = strlen(key);
	FILE *f;
	int found = -1;

	if (!strncmp(path, STATE, strlen(STATE)))
		return bus_value(path + strlen(STATE), key, out, len);
	f = fopen(path, "r");

	if (!f)
		return -1;
	while (fgets(line, sizeof(line), f))
		if (!strncmp(line, key, klen) && line[klen] == '=') {
			line[strcspn(line, "\r\n")] = 0;
			snprintf(out, len, "%s", line + klen + 1);
			found = 0;
		}
	fclose(f);
	return found;
}

uint32_t now_ms(void)
{
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec * 1000u + ts.tv_nsec / 1000000u;
}

/* retoon/ui: what the web interface shows about this program */
static char status_keys[8][24], status_vals[8][1000];	/* pages: dash.c */

void set_status(const char *key, const char *value)
{
	char *out = NULL;
	size_t out_len = 0;
	FILE *f;
	int i;

	for (i = 0; i < 8 && status_keys[i][0] && strcmp(status_keys[i], key); i++)
		;
	if (i == 8 || (status_keys[i][0] && !strcmp(status_vals[i], value)))
		return;
	snprintf(status_keys[i], sizeof(status_keys[i]), "%s", key);
	snprintf(status_vals[i], sizeof(status_vals[i]), "%s", value);
	f = open_memstream(&out, &out_len);
	if (!f)
		return;
	for (i = 0; i < 8 && status_keys[i][0]; i++)
		fprintf(f, "%s=%s\n", status_keys[i], status_vals[i]);
	fclose(f);
	bus_put("ui", out);
	free(out);
}

#define JOB_TIMEOUT_MS 120000u
#define JOB_MAX_OUTPUT (1024u * 1024u)
#define JOB_POLL_BYTES (64u * 1024u)
#define JOB_MAX_ACTIVE 16u

struct job {
	pid_t pid;
	int fd, status;
	uint32_t until;
	bool exited, failed;
	char *out;
	size_t len;
	job_cb cb;
	void *user;
	struct job *next;
};
static struct job *jobs;

int job_run(char *const argv[], job_cb cb, void *user)
{
	int p[2];
	struct job *j;
	pid_t pid;
	unsigned active = 0;

	for (j = jobs; j; j = j->next)
		if (++active >= JOB_MAX_ACTIVE)
			return -1;
	j = calloc(1, sizeof(*j));
	if (!j)
		return -1;
	j->out = calloc(1, 1);
	if (!j->out || pipe(p)) {
		free(j->out);
		free(j);
		return -1;
	}
	pid = fork();
	if (pid < 0) {
		close(p[0]);
		close(p[1]);
		free(j->out);
		free(j);
		return -1;
	}
	if (!pid) {
		int null = open("/dev/null", O_RDWR);

		setpgid(0, 0);
		dup2(null, 0);
		dup2(p[1], 1);
		dup2(null, 2);
		for (int fd = 3; fd < 64; fd++)
			close(fd);
		execv(argv[0], argv);
		_exit(127);
	}
	setpgid(pid, pid);
	close(p[1]);
	fcntl(p[0], F_SETFL, O_NONBLOCK);
	j->until = now_ms() + JOB_TIMEOUT_MS;
	j->pid = pid;
	j->fd = p[0];
	j->cb = cb;
	j->user = user;
	j->next = jobs;
	jobs = j;
	return 0;
}

static void job_abort(struct job *j)
{
	j->failed = true;
	/* Include a helper's descendants, which may have inherited stdout. */
	if (kill(-j->pid, SIGKILL) && !j->exited)
		kill(j->pid, SIGKILL);
	if (j->fd >= 0)
		close(j->fd);
	j->fd = -1;
}

void jobs_poll(void)
{
	struct job **pp = &jobs, *j;
	char buf[4096];

	while ((j = *pp)) {
		size_t work = 0;

		if (!j->failed && (int32_t)(now_ms() - j->until) >= 0)
			job_abort(j);
		while (j->fd >= 0 && work < JOB_POLL_BYTES) {
			ssize_t n = read(j->fd, buf, sizeof(buf));

			if (n > 0) {
				char *out;

				if ((size_t)n > JOB_MAX_OUTPUT - j->len ||
					!(out = realloc(j->out, j->len + n + 1))) {
					job_abort(j);
					break;
				}
				j->out = out;
				memcpy(j->out + j->len, buf, n);
				j->len += n;
				work += n;
				j->out[j->len] = 0;
				continue;
			}
			if (n < 0 && (errno == EAGAIN || errno == EINTR))
				break;
			if (n < 0)
				j->failed = true;
			close(j->fd);
			j->fd = -1;
		}
		if (!j->exited && j->fd < 0) {
			/* Keep the leader unreaped while descendants may own stdout:
			   its PID cannot be reused before a timeout kills the group. */
			pid_t r = waitpid(j->pid, &j->status, WNOHANG);

			if (r == j->pid)
				j->exited = true;
			else if (r < 0 && errno != EINTR) {
				j->exited = true;
				j->failed = true;
			}
		}
		if (!j->exited || j->fd >= 0) {
			pp = &j->next;
			continue;
		}
		*pp = j->next;
		if (j->cb)
			j->cb(!j->failed && WIFEXITED(j->status) ? WEXITSTATUS(j->status) : -1,
				  j->out, j->user);
		free(j->out);
		free(j);
	}
}
