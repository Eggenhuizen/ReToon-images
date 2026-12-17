/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Internal helpers shared by the dashboard and built-in temperature app. */
#ifndef TOON_DASHBOARD_H
#define TOON_DASHBOARD_H
#include "ui.h"

static inline lv_obj_t *box(lv_obj_t *parent, int w, int h)
{
	lv_obj_t *o = lv_obj_create(parent);

	lv_obj_remove_style_all(o);
	lv_obj_set_size(o, w, h);
	lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
	return o;
}

static inline lv_obj_t *text(lv_obj_t *parent, const lv_font_t *font, uint32_t color, const char *s)
{
	lv_obj_t *l = lv_label_create(parent);

	lv_label_set_text(l, s ? s : "");	/* first: the default text has letters icon fonts lack */
	lv_obj_set_style_text_font(l, font, 0);
	lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
	return l;
}

static inline lv_obj_t *small_button(lv_obj_t *parent, const char *label, const lv_font_t *font)
{
	lv_obj_t *b = lv_button_create(parent);
	lv_obj_t *l = text(b, font, C_TEXT, label);

	lv_obj_set_style_bg_color(b, lv_color_hex(C_CARD_HI), 0);
	lv_obj_set_style_bg_color(b, lv_color_hex(C_ACCENT), LV_STATE_CHECKED);
	lv_obj_set_style_shadow_width(b, 0, 0);
	lv_obj_set_style_radius(b, S(10), 0);
	lv_obj_set_style_pad_all(b, 0, 0);
	lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
	lv_obj_center(l);
	return b;
}

cJSON *dash_read_json(const char *path);
#endif
