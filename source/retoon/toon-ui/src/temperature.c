// SPDX-License-Identifier: GPL-2.0-or-later
/* Built-in app. Keep access to thermostat.json local to the display
   without giving third-party JavaScript apps access to the filesystem. */
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include "dashboard.h"

static int return_view = -1;

/* Local editor for the same configuration used by the web interface. */
#define PROGRAM_CONF CONFIG_DIR "/thermostat.json"
#define PROGRAM_ROWS 3
#define PROGRAM_LIMIT 84

static const char *const program_keys[] = { "presets", "program", "program_enabled" };
static const char *const stand_keys[] = { "comfort", "home", "sleep", "away" };
static const char *const stand_nl[] = { "Comfort", "Thuis", "Slapen", "Weg" };
static const char *const stand_en[] = { "Comfort", "Home", "Sleep", "Away" };
static lv_obj_t *program_screen;
static cJSON *program_original, *program_draft;
static int program_day, program_page;
static enum { PROGRAM_PRESETS, PROGRAM_WEEK, PROGRAM_DAY } program_view;
static const char *program_message;
static int edit_index, edit_stand, edit_digits, undo_day, undo_index;
static char edit_time[12];
static bool editing, edit_keypad;
static cJSON *deleted_step;

static const char *program_label(const char *nl, const char *en)
{
	return lang_nl ? nl : en;
}

static cJSON *program_read(void)
{
	struct stat st;
	cJSON *doc;

	if (stat(PROGRAM_CONF, &st))
		return errno == ENOENT ? cJSON_CreateObject() : NULL;
	doc = dash_read_json(PROGRAM_CONF);
	if (cJSON_IsObject(doc))
		return doc;
	cJSON_Delete(doc);
	return NULL;
}

static void program_put(cJSON *doc, const char *key, cJSON *value)
{
	if (cJSON_GetObjectItemCaseSensitive(doc, key))
		cJSON_ReplaceItemInObjectCaseSensitive(doc, key, value);
	else
		cJSON_AddItemToObject(doc, key, value);
}

static cJSON *program_value(cJSON *doc, int key)
{
	return cJSON_GetObjectItemCaseSensitive(doc, program_keys[key]);
}

static cJSON *program_steps(void)
{
	return cJSON_GetArrayItem(program_value(program_draft, 1), program_day);
}

static bool program_write(cJSON *doc)
{
	char path[] = PROGRAM_CONF ".XXXXXX";
	char *json = cJSON_PrintUnformatted(doc);
	int fd = json ? mkstemp(path) : -1;
	bool remounted = false, ok = false;
	FILE *f;

	if (json && fd < 0 && errno == EROFS &&
	    system("mount -o remount,rw /mnt/data 2>/dev/null") == 0) {
		remounted = true;
		memcpy(path, PROGRAM_CONF ".XXXXXX", sizeof(path));
		fd = mkstemp(path);
	}
	f = fd < 0 ? NULL : fdopen(fd, "w");

	if (f) {
		ok = fputs(json, f) >= 0 && fflush(f) == 0 && fsync(fd) == 0;
		if (fclose(f))
			ok = false;
		if (ok)
			ok = rename(path, PROGRAM_CONF) == 0;
	} else if (fd >= 0) {
		close(fd);
	}
	if (fd >= 0 && !ok)
		unlink(path);
	if (remounted)
		(void)system("mount -o remount,ro /mnt/data 2>/dev/null");
	cJSON_free(json);
	return ok;
}

static void program_draw(void);

void temperature_dismiss(void)
{
	if (!program_screen)
		return;
	return_view = -1;
	lv_obj_delete_async(program_screen);
	program_screen = NULL;
	cJSON_Delete(deleted_step);
	deleted_step = NULL;
	cJSON_Delete(program_original);
	cJSON_Delete(program_draft);
	program_original = program_draft = NULL;
}

bool temperature_editing(void)
{
	return program_screen && editing;
}

void temperature_dim(bool dim)
{
	if (!program_screen)
		return;
	if (dim)
		lv_obj_add_flag(program_screen, LV_OBJ_FLAG_HIDDEN);
	else
		lv_obj_remove_flag(program_screen, LV_OBJ_FLAG_HIDDEN);
}

void temperature_close(void)
{
	int back = return_view;

	temperature_dismiss();
	if (back >= 0)
		dash_show(back);
}

static void program_close(lv_event_t *ev)
{
	(void)ev;
	temperature_close();
}

static int program_minute(cJSON *step)
{
	const char *time = cJSON_GetStringValue(cJSON_GetArrayItem(step, 0));
	int hour, minute;

	if (!time || sscanf(time, "%d:%d", &hour, &minute) != 2 ||
	    hour < 0 || hour > 23 || minute < 0 || minute > 59)
		return -1;
	return hour * 60 + minute;
}

static int program_stand(cJSON *step)
{
	const char *name = cJSON_GetStringValue(cJSON_GetArrayItem(step, 1));

	for (int i = 0; name && i < 4; i++)
		if (!strcmp(name, stand_keys[i]))
			return i;
	return -1;
}

static const char *program_error(cJSON *week, bool enabled)
{
	int count = 0;

	for (int d = 0; d < 7; d++) {
		bool seen[1440] = { false };
		cJSON *step;

		cJSON_ArrayForEach(step, cJSON_GetArrayItem(week, d)) {
			int minute = program_minute(step);

			if (minute < 0 || program_stand(step) < 0)
				return program_label("Controleer de tijd en de stand.", "Check the time and preset.");
			if (seen[minute])
				return program_label("Deze tijd is al in gebruik. Kies een andere tijd.",
						     "This time is already in use. Choose another time.");
			seen[minute] = true;
			count++;
		}
	}
	if (count > PROGRAM_LIMIT)
		return program_label("Maximaal 84 schakelmomenten per week.", "Up to 84 transitions per week.");
	if (enabled && !count)
		return program_label("Een actief programma heeft minstens één schakelmoment nodig.",
				     "An active program needs at least one transition.");
	return NULL;
}

static void program_sort_day(cJSON *day)
{
	/* A web client may have saved transitions in a different order. */
	int count = cJSON_GetArraySize(day);
	if (count > PROGRAM_LIMIT)
		return;
	for (int i = 1; i < count; i++) {
		cJSON *step = cJSON_GetArrayItem(day, i);
		int at = program_minute(step), pos = i;

		while (pos && program_minute(cJSON_GetArrayItem(day, pos - 1)) > at)
			pos--;
		if (pos != i) {
			cJSON_DetachItemViaPointer(day, step);
			cJSON_InsertItemInArray(day, pos, step);
		}
	}
}

static void program_reset_draft(void)
{
	cJSON *week;

	cJSON_Delete(program_draft);
	program_draft = cJSON_Duplicate(program_original, true);
	if (program_draft) {
		if (!cJSON_IsObject(program_value(program_draft, 0)))
			program_put(program_draft, "presets", cJSON_CreateObject());
		week = program_value(program_draft, 1);
		if (!cJSON_IsArray(week)) {
			week = cJSON_CreateArray();
			program_put(program_draft, "program", week);
		}
		for (int d = 0; d < 7; d++) {
			cJSON *day = cJSON_GetArrayItem(week, d);

			if (!day)
				cJSON_AddItemToArray(week, cJSON_CreateArray());
			else if (!cJSON_IsArray(day))
				cJSON_ReplaceItemInArray(week, d, cJSON_CreateArray());
			else
				program_sort_day(day);
		}
	}
}

/* Commit only the field that was edited. Keep the screen open and restore
   the last saved values if the change is invalid or cannot be written. */
static bool program_save(int key)
{
	int lock = open("/run/toon/thermostat-write.lock", O_RDWR | O_CREAT | O_CLOEXEC, 0600);
	cJSON *latest = NULL, *before, *now, *value;
	bool saved = false;

	program_message = program_label("Opslaan mislukt. Probeer opnieuw.", "Could not save. Try again.");
	if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB))
		goto done;
	latest = program_read();
	if (!latest)
		goto done;
	before = program_value(program_original, key);
	now = program_value(latest, key);
	value = program_value(program_draft, key);
	if (before != now && !cJSON_Compare(before, now, true)) {
		program_message = program_label("Instellingen elders gewijzigd. Controleer en probeer opnieuw.",
						"Settings changed elsewhere. Check and try again.");
		editing = false;
		goto refresh;
	}
	program_put(latest, program_keys[key], cJSON_Duplicate(value, true));
	if (!value || !cJSON_Compare(program_value(latest, key), value, true))
		goto done;
	if (key != 0) {
		const char *error = program_error(program_value(latest, 1),
						  cJSON_IsTrue(program_value(latest, 2)));
		if (error) {
			program_message = error;
			goto done;
		}
	}
	if (!program_write(latest))
		goto done;
	saved = true;
	program_message = NULL;
refresh:
	/* A different week invalidates the remembered position of a deleted step. */
	if (deleted_step && !cJSON_Compare(program_value(latest, 1), program_value(program_original, 1), true)) {
		cJSON_Delete(deleted_step);
		deleted_step = NULL;
	}
	cJSON_Delete(program_original);
	program_original = latest;
	latest = NULL;
done:
	if (lock >= 0)
		close(lock);
	cJSON_Delete(latest);
	program_reset_draft();
	while (program_page && program_page * PROGRAM_ROWS >= cJSON_GetArraySize(program_steps()))
		program_page--;
	return saved;
}

static double program_temperature(int stand)
{
	static const double defaults[] = { 20, 18, 15, 12 };
	cJSON *v = cJSON_GetObjectItemCaseSensitive(program_value(program_draft, 0),
						   stand_keys[stand]);

	return cJSON_IsNumber(v) ? fmin(30, fmax(6, v->valuedouble)) : defaults[stand];
}

static void program_adjust(lv_event_t *ev)
{
	int action = (intptr_t)lv_event_get_user_data(ev);
	int stand = action / 2;
	double current = program_temperature(stand);
	double next = fmin(30, fmax(6, current + (action % 2 ? .5 : -.5)));

	if (next == current)
		return;

	program_put(program_value(program_draft, 0), stand_keys[stand],
		    cJSON_CreateNumber(next));
	program_save(0);
	program_draw();
}

static void program_select(lv_event_t *ev)
{
	program_message = NULL;
	program_day = (intptr_t)lv_event_get_user_data(ev);
	program_view = PROGRAM_DAY;
	program_page = 0;
	program_draw();
}

static void program_turn_page(lv_event_t *ev)
{
	program_message = NULL;
	program_page += (intptr_t)lv_event_get_user_data(ev);
	program_draw();
}

static void program_toggle(lv_event_t *ev)
{
	(void)ev;
	program_put(program_draft, "program_enabled",
		    cJSON_CreateBool(!cJSON_IsTrue(program_value(program_draft, 2))));
	program_save(2);
	program_draw();
}

static void program_edit(lv_event_t *ev)
{
	edit_index = (intptr_t)lv_event_get_user_data(ev);
	if (edit_index < 0) {
		int total = 0;
		for (int i = 0; i < 7; i++)
			total += cJSON_GetArraySize(cJSON_GetArrayItem(program_value(program_draft, 1), i));
		if (total >= PROGRAM_LIMIT) {
			program_message = program_label("Maximaal 84 schakelmomenten per week.",
							"Up to 84 transitions per week.");
			program_draw();
			return;
		}
	}
	cJSON *step = cJSON_GetArrayItem(program_steps(), edit_index);
	int minute = program_minute(step);

	editing = true;
	edit_keypad = minute < 0;
	edit_digits = 0;
	edit_stand = program_stand(step);
	if (minute < 0)
		strcpy(edit_time, "--:--");
	else
		snprintf(edit_time, sizeof(edit_time), "%02d:%02d", minute / 60, minute % 60);
	program_message = NULL;
	program_draw();
}

static void program_cancel_edit(lv_event_t *ev)
{
	(void)ev;
	editing = false;
	program_message = NULL;
	program_draw();
}

/* Only change the draft. The existing Apply action validates and commits it. */
static void program_shift_time(lv_event_t *ev)
{
	int delta = (intptr_t)lv_event_get_user_data(ev);
	int hour, minute;

	if (sscanf(edit_time, "%d:%d", &hour, &minute) != 2)
		return;
	int next = hour * 60 + minute + delta;
	if (next < 0 || next >= 1440) {
		program_message = program_label("Kies een tijd op dezelfde dag.",
						"Choose a time on the same day.");
	} else {
		snprintf(edit_time, sizeof(edit_time), "%02d:%02d", next / 60, next % 60);
		program_message = NULL;
	}
	program_draw();
}

static void program_toggle_keypad(lv_event_t *ev)
{
	(void)ev;
	edit_keypad = !edit_keypad;
	edit_digits = 0;
	program_message = NULL;
	program_draw();
}

static void program_digit(lv_event_t *ev)
{
	int digit = (intptr_t)lv_event_get_user_data(ev);

	program_message = NULL;
	if (digit < 0) {
		strcpy(edit_time, "--:--");
		edit_digits = 0;
	} else if (edit_digits == 4) {
		program_message = program_label("Tik op Wis om een nieuwe tijd in te voeren.",
						"Tap Clear to enter a new time.");
	} else {
		if ((!edit_digits && digit > 2) ||
		    (edit_digits == 1 && edit_time[0] == '2' && digit > 3) ||
		    (edit_digits == 2 && digit > 5)) {
			program_message = program_label("Voer een tijd in van 00:00 tot 23:59.",
							"Enter a time from 00:00 to 23:59.");
		} else {
			if (!edit_digits)
				strcpy(edit_time, "--:--");
			edit_time[edit_digits + (edit_digits >= 2)] = '0' + digit;
			edit_digits++;
		}
	}
	program_draw();
}

static void program_choose_stand(lv_event_t *ev)
{
	edit_stand = (intptr_t)lv_event_get_user_data(ev);
	program_message = NULL;
	program_draw();
}

static void program_apply_step(lv_event_t *ev)
{
	cJSON *steps = program_steps();
	(void)ev;

	if (strchr(edit_time, '-') || edit_stand < 0) {
		program_message = program_label("Vul vier cijfers in en kies een stand.",
						"Enter four digits and choose a preset.");
		program_draw();
		return;
	}
	const char *entry[] = { edit_time, stand_keys[edit_stand] };
	cJSON *step = cJSON_CreateStringArray(entry, 2);
	bool added = edit_index < 0;

	if (!step || !(added ? cJSON_AddItemToArray(steps, step) :
			       cJSON_ReplaceItemInArray(steps, edit_index, step))) {
		cJSON_Delete(step);
		program_message = program_label("Opslaan mislukt.", "Could not save.");
	} else {
		/* Keep the edited transition visible even when its time changes page. */
		int position = 0, minute = program_minute(step);
		cJSON *item;

		cJSON_ArrayForEach(item, steps) {
			if (program_minute(item) < minute)
				position++;
		}
		cJSON_DetachItemViaPointer(steps, step);
		cJSON_InsertItemInArray(steps, position, step);
		if (program_save(1)) {
			editing = false;
			program_page = position / PROGRAM_ROWS;
		}
	}
	program_draw();
}

static void program_delete_step(lv_event_t *ev)
{
	int index = (intptr_t)lv_event_get_user_data(ev);
	cJSON *step = cJSON_DetachItemFromArray(program_steps(), index);

	if (step && program_save(1)) {
		cJSON_Delete(deleted_step);
		deleted_step = step;
		undo_day = program_day;
		undo_index = index;
	} else {
		cJSON_Delete(step);
	}
	program_draw();
}

static void program_undo(lv_event_t *ev)
{
	(void)ev;
	cJSON *step = cJSON_Duplicate(deleted_step, true);
	if (!step || !cJSON_InsertItemInArray(program_steps(), undo_index, step)) {
		cJSON_Delete(step);
		program_message = program_label("Herstellen mislukt.", "Could not restore.");
	} else if (program_save(1)) {
		program_page = undo_index / PROGRAM_ROWS;
	}
	program_draw();
}

static void program_highlight(lv_obj_t *button)
{
	lv_obj_add_state(button, LV_STATE_CHECKED);
	lv_obj_set_style_bg_color(button, lv_color_hex(C_SEL), LV_STATE_CHECKED);
	lv_obj_set_style_border_width(button, S(3), LV_STATE_CHECKED);
	lv_obj_set_style_border_color(button, lv_color_hex(C_ACCENT), LV_STATE_CHECKED);
	lv_obj_set_style_text_color(lv_obj_get_child(button, 0), lv_color_hex(C_SEL_TEXT), 0);
}

static lv_obj_t *program_button(const char *label, int x, int y, int w,
			       lv_event_cb_t callback, int action)
{
	lv_obj_t *b = small_button(program_screen, label, f_body);

	lv_obj_set_size(b, S(w), S(48));
	lv_obj_set_pos(b, S(x), S(y));
	lv_obj_add_event_cb(b, callback, LV_EVENT_CLICKED, (void *)(intptr_t)action);
	return b;
}

static void program_text(const char *label, int x, int y, const lv_font_t *font)
{
	lv_obj_set_pos(text(program_screen, font, C_TEXT, label), S(x), S(y));
}

static const uint32_t program_colors[] = { 0xc14c1b, 0xefc637, 0x5554bf, 0x087c99 };
static const uint32_t program_night_ink[] = { 0xff854e, 0xefc637, 0xa39aff, 0x40c9e8 };

static void program_show_view(lv_event_t *ev)
{
	program_message = NULL;
	program_view = (intptr_t)lv_event_get_user_data(ev);
	program_draw();
}

static lv_obj_t *program_block(int x, int y, int w, int h, uint32_t color)
{
	lv_obj_t *block = box(program_screen, S(w), S(h));

	lv_obj_set_pos(block, S(x), S(y));
	lv_obj_set_style_bg_opa(block, LV_OPA_COVER, 0);
	lv_obj_set_style_bg_color(block, lv_color_hex(color), 0);
	lv_obj_remove_flag(block, LV_OBJ_FLAG_CLICKABLE);
	return block;
}

static void program_format_temperature(char *out, size_t size, int stand, bool compact)
{
	snprintf(out, size, "%.1f%s", program_temperature(stand), compact ? "°" : " °C");
	if (lang_nl) {
		char *decimal = strchr(out, '.');

		if (decimal)
			*decimal = ',';
	}
}

static void program_draw_presets(const char *const *stands)
{
	/* Screen order differs from the configuration and week program. */
	static const int order[] = { 3, 1, 2, 0 }; /* away, home, sleep, comfort */
	bool day = dash_theme_day();

	for (int pos = 0; pos < 4; pos++) {
		int i = order[pos], x = 36 + pos % 2 * 490, y = 138 + pos / 2 * 178;
		uint32_t ink = day || i == 1 ? 0xffffff : program_night_ink[i];
		uint32_t symbol = day ? (i == 1 ? 0x946900 : program_colors[i]) : program_night_ink[i];
		char temperature[24];
		lv_obj_t *card = program_block(x, y, 462, 154, day ? program_colors[i] : 0x000000);

		lv_obj_set_style_radius(card, S(7), 0);
		lv_obj_set_pos(text(card, f_head, ink, stands[i]), S(22), S(15));
		program_format_temperature(temperature, sizeof(temperature), i, true);
		lv_obj_t *value = text(card, f_big, ink, temperature);
		lv_obj_set_pos(value, S(20), S(46));
		lv_obj_t *leaf = text(card, i_small, ink, mdi("mdi:sprout", "mdi:leaf"));
		lv_obj_align_to(leaf, value, LV_ALIGN_OUT_RIGHT_MID, S(24), S(9));

		for (int row = 0; row < 2; row++) {
			lv_obj_t *button = small_button(card, row ? "−" : "+", f_mid);

			lv_obj_set_size(button, S(56), S(56));
			lv_obj_set_pos(button, S(384), S(14 + row * 70));
			lv_obj_set_style_radius(button, S(6), 0);
			lv_obj_set_style_bg_color(button, lv_color_hex(day ? 0xffffff : 0x000000), 0);
			lv_obj_set_style_bg_color(button, lv_color_hex(day ? 0xdce3ec : 0x26303c), LV_STATE_PRESSED);
			if (!day) {
				lv_obj_set_style_border_width(button, S(2), 0);
				lv_obj_set_style_border_color(button, lv_color_hex(symbol), 0);
			}
			lv_obj_set_style_text_color(lv_obj_get_child(button, 0), lv_color_hex(symbol), 0);
			lv_obj_add_event_cb(button, program_adjust, LV_EVENT_CLICKED,
					    (void *)(intptr_t)(2 * i + (row == 0)));
		}
	}
	if (!program_message) {
		lv_obj_t *hint = text(program_screen, f_body, C_TEXT,
			program_label("Wijzigingen worden direct opgeslagen en gelden ook voor het weekprogramma.",
				      "Changes are saved immediately and also apply to the week program."));

		lv_obj_set_style_text_align(hint, LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_align(hint, LV_ALIGN_TOP_MID, 0, S(480));
	}
}

static void program_draw_week(const char *const *days, const char *const *stands)
{
	cJSON *week = program_value(program_draft, 1);
	int active = -1;
	bool enabled = cJSON_IsTrue(program_value(program_draft, 2));

	program_button(enabled ? program_label("Programma aan", "Program on") :
			       program_label("Programma uit", "Program off"),
		       794, 74, 206, program_toggle, 0);
	for (int i = 0; i < 5; i++) {
		char hour[8];

		snprintf(hour, sizeof(hour), "%02d:00", i * 6);
		lv_obj_t *tick = text(program_screen, f_small, C_TEXT, hour);
		lv_obj_set_width(tick, S(64));
		lv_obj_set_style_text_align(tick, i == 0 ? LV_TEXT_ALIGN_LEFT :
					    i == 4 ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_set_pos(tick, S(134 + i * 866 / 4 - (i == 0 ? 0 : i == 4 ? 64 : 32)), S(123));
	}
	/* Begin Monday with the last transition of the previous week. */
	for (int d = 0; d < 7; d++) {
		cJSON *step;
		int latest = -1;

		cJSON_ArrayForEach(step, cJSON_GetArrayItem(week, d)) {
			int at = program_minute(step), stand = program_stand(step);

			if (at >= 0 && at >= latest && stand >= 0) {
				latest = at;
				active = stand;
			}
		}
	}
	for (int d = 0; d < 7; d++) {
		int y = 146 + d * 49, start = 0;
		cJSON *steps = cJSON_GetArrayItem(week, d), *step;

		lv_obj_t *day = program_button(days[d], 24, y, 976, program_select, d);
		lv_obj_set_height(day, S(45));
		lv_obj_align(lv_obj_get_child(day, 0), LV_ALIGN_LEFT_MID, S(30), 0);
		lv_obj_set_style_bg_color(day, lv_color_hex(C_SEL), LV_STATE_PRESSED);
		program_block(134, y + 8, 866, 32, C_CARD);
		while (start < 1440) {
			int end = 1440, next = -1;

			cJSON_ArrayForEach(step, steps) {
				int at = program_minute(step), stand = program_stand(step);

				if (stand < 0 || at < start)
					continue;
				if (at == start)
					active = stand;
				else if (at < end) {
					end = at;
					next = stand;
				}
			}
			int left = S(134 + start * 866 / 1440);
			int right = S(134 + end * 866 / 1440);

			if (active >= 0 && right > left) {
				lv_obj_t *block = program_block(0, y + 8, 1, 32, program_colors[active]);

				lv_obj_set_x(block, left);
				lv_obj_set_width(block, right - left);
				if (right - left >= S(3)) {
					lv_obj_set_style_border_side(block, LV_BORDER_SIDE_LEFT, 0);
					lv_obj_set_style_border_width(block, 1, 0);
					lv_obj_set_style_border_color(block, lv_color_white(), 0);
				}
				if (right - left >= S(22)) {
					char initial[] = { stands[active][0], 0 };
					lv_obj_center(text(block, f_small, active == 1 ? 0x483500 : 0xffffff,
							   right - left >= S(88) ? stands[active] : initial));
				}
			}
			start = end;
			if (next >= 0)
				active = next;
		}
	}
	for (int i = 0; i < 4; i++) {
		int x = 24 + i * 246;
		char label[64], temperature[24];

		program_format_temperature(temperature, sizeof(temperature), i, false);
		program_block(x, 506, 14, 14, program_colors[i]);
		snprintf(label, sizeof(label), "%s  %s", stands[i], temperature);
		program_text(label, x + 24, 501, f_small);
	}
}

static void program_draw_picker(const char *day, const char *const *stands)
{
	char title[96];
	snprintf(title, sizeof(title), "%s  ·  %s", day,
		 edit_index < 0 ? program_label("Nieuw schakelmoment", "New transition") :
				  program_label("Schakelmoment wijzigen", "Edit transition"));
	program_text(title, 24, 78, f_head);
	if (!edit_keypad) {
		program_text(program_label("Tijd", "Time"), 24, 142, f_body);
		lv_obj_t *minus = program_button("−5 min", 24, 202, 114, program_shift_time, -5);
		lv_obj_t *time = program_button(edit_time, 150, 202, 160, program_toggle_keypad, 0);
		lv_obj_t *plus = program_button("+5 min", 322, 202, 114, program_shift_time, 5);

		lv_obj_set_height(minus, S(64));
		lv_obj_set_height(time, S(64));
		lv_obj_set_height(plus, S(64));
		lv_obj_set_style_text_font(lv_obj_get_child(time, 0), f_mid, 0);
		program_text(program_label("Tik op de tijd voor cijferinvoer.",
					   "Tap the time to enter digits."), 24, 288, f_body);
	} else {
		program_text(edit_time, 24, 132, f_mid);
		program_text(program_label("Tijd (uu:mm)", "Time (hh:mm)"), 172, 142, f_body);
		for (int n = 0; n < 9; n++)
			program_button((char[]){ '1' + n, 0 }, 24 + n % 3 * 126, 202 + n / 3 * 68,
				       114, program_digit, n + 1);
		if (!strchr(edit_time, '-'))
			program_button("±5 min", 24, 406, 114, program_toggle_keypad, 0);
		program_button("0", 150, 406, 114, program_digit, 0);
		program_button(program_label("Wis", "Clear"), 276, 406, 114, program_digit, -1);
	}
	program_text(program_label("Stand", "Preset"), 486, 142, f_body);
	for (int i = 0; i < 4; i++) {
		lv_obj_t *b = program_button(stands[i], 486, 202 + i * 68, 340, program_choose_stand, i);
		if (i == edit_stand)
			program_highlight(b);
	}
}

static void program_draw(void)
{
	static const char *const nl[] = { "Ma", "Di", "Wo", "Do", "Vr", "Za", "Zo" };
	static const char *const en[] = { "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun" };
	const char *const *stands = lang_nl ? stand_nl : stand_en;
	const char *presets = program_label("Temperatuurstanden", "Preset temperatures");
	const char *week = program_label("Weekprogramma", "Week program");
	bool on_presets = program_view == PROGRAM_PRESETS;
	int count = cJSON_GetArraySize(program_steps());

	lv_obj_clean(program_screen);
	lv_obj_t *icon = text(program_screen, i_mid, C_ACCENT, mdi("mdi:tune-vertical", "mdi:thermometer"));
	lv_obj_set_pos(icon, S(24), S(18));
	program_text(on_presets ? presets : week, 66, 20, f_head);

	const int footer_y = 538;
	if (!editing || !program_draft)
		program_button(program_label("Sluiten", "Close"), 872, footer_y, 128, program_close, 0);
	if (!program_draft) {
		program_text(program_label("Instellingen kunnen niet worden gelezen.",
					   "Could not read thermostat settings."), 24, 80, f_body);
		return;
	}
	if (program_message) {
		lv_obj_t *message = text(program_screen, f_body, C_TEXT, program_message);

		lv_obj_set_width(message, S(818));
		lv_label_set_long_mode(message, LV_LABEL_LONG_WRAP);
		lv_obj_set_pos(message, S(24), S(editing ? 470 : footer_y));
	}
	if (editing) {
		program_draw_picker(lang_nl ? nl[program_day] : en[program_day], stands);
		program_button(program_label("Annuleren", "Cancel"), 590, footer_y, 180, program_cancel_edit, 0);
		program_button(edit_index < 0 ? program_label("Toevoegen", "Add") : program_label("Toepassen", "Apply"),
			       784, footer_y, 216, program_apply_step, 0);
		return;
	}
	program_button(on_presets ? week : presets, 24, 74, 244, program_show_view,
		       on_presets ? PROGRAM_WEEK : PROGRAM_PRESETS);
	if (on_presets) {
		program_draw_presets(stands);
		return;
	}
	if (program_view == PROGRAM_WEEK) {
		program_draw_week(lang_nl ? nl : en, stands);
		return;
	}
	program_button(program_label("Weekoverzicht", "Week overview"), 794, 74, 206,
		       program_show_view, PROGRAM_WEEK);
	for (int i = 0; i < 7; i++) {
		lv_obj_t *b = program_button(lang_nl ? nl[i] : en[i], 24 + i * 142, 147, 124, program_select, i);

		if (i == program_day)
			program_highlight(b);
	}
	if (!count)
		program_text(program_label("Geen schakelmomenten op deze dag.", "No transitions on this day."),
			     24, 222, f_body);
	for (int row = 0; row < PROGRAM_ROWS && program_page * PROGRAM_ROWS + row < count; row++) {
		int index = program_page * PROGRAM_ROWS + row, y = 210 + row * 64;
		cJSON *step = cJSON_GetArrayItem(program_steps(), index);
		int stand = program_stand(step), minute = program_minute(step);
		char time[12] = "--:--";

		if (minute >= 0)
			snprintf(time, sizeof(time), "%02d:%02d", minute / 60, minute % 60);
		program_button(time, 24, y, 206, program_edit, index);
		program_button(stand >= 0 ? stands[stand] : "-", 244, y, 530, program_edit, index);
		program_button(program_label("Verwijder", "Remove"), 794, y, 206, program_delete_step, index);
	}
	program_button(program_label("+ Schakelmoment", "+ Transition"), 24, 420, 240, program_edit, -1);
	if (deleted_step && undo_day == program_day)
		program_button(program_label("Ongedaan maken", "Undo deletion"), 278, 420, 240, program_undo, 0);
	if (program_page > 0)
		program_button(program_label("Vorige", "Previous"), 690, 420, 144, program_turn_page, -1);
	if ((program_page + 1) * PROGRAM_ROWS < count)
		program_button(program_label("Volgende", "Next"), 846, 420, 154, program_turn_page, 1);
}

void temperature_open(int back)
{
	if (program_screen) {
		lv_obj_set_style_bg_color(program_screen, lv_color_hex(C_BG), 0);
		program_draw();
		return;
	}
	return_view = back;
	editing = false;
	program_day = program_page = 0;
	program_view = PROGRAM_PRESETS;
	program_message = NULL;
	program_original = program_read();
	program_reset_draft();
	program_screen = box(lv_layer_top(), SCREEN_W, SCREEN_H);
	lv_obj_add_flag(program_screen, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_remove_flag(program_screen, LV_OBJ_FLAG_GESTURE_BUBBLE);
	lv_obj_set_style_bg_color(program_screen, lv_color_hex(C_BG), 0);
	lv_obj_set_style_bg_opa(program_screen, LV_OPA_COVER, 0);
	program_draw();
}

bool temperature_card(const cJSON *card)
{
	const char *type = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(card, "type"));
	const char *id = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(card, "app"));

	return type && !strcmp(type, "custom:retoon-app") && id && !strcmp(id, "retoon-temperature");
}

static void launch(lv_event_t *ev)
{
	(void)ev;
	temperature_open(-1);
}

lv_obj_t *temperature_tile(lv_obj_t *parent, int w)
{
	lv_obj_t *tile = small_button(parent, program_label("Temperatuur", "Temperature"), f_head);

	lv_obj_set_size(tile, w, S(136));
	lv_obj_add_event_cb(tile, launch, LV_EVENT_CLICKED, NULL);
	return tile;
}
