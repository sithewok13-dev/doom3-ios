/*
 * MOVE BUTTONS: where a button may be dropped, and the moves kept as text.
 * See IOSTouchLayout.h.
 */

#include "IOSTouchLayout.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

// the search's step between tries (points)
#define IOSTOUCHLAYOUT_STEP 2.0f

int IOSTouchLayout_Fits(const iosTouchCircle_t* c, const iosTouchArea_t* a)
{
	float top = a->insT + a->margin, bottom = a->h - a->insB - a->margin;
	if (c->y - c->r < top - 0.01f || c->y + c->r > bottom + 0.01f) return 0;
	float left, right;
	if (fabsf(c->y - a->h * 0.5f) < a->island + c->r) {
		// level with the Dynamic Island: inside the safe area (as the FIRE
		// cluster keeps there)
		left = a->insL;
		right = a->w - a->insR;
	} else if (c->y - c->r < top + a->cornerZone) {
		// near the top, by the rounded corners: as the top row
		left = a->insL + a->margin;
		right = a->w - a->insR - a->margin;
	} else {
		left = a->edge;
		right = a->w - a->edge;
	}
	return c->x - c->r >= left - 0.01f && c->x + c->r <= right + 0.01f;
}

// whether the moving group, moved by (dx, dy), fits (and keeps gap from the
// fixed ones, with gap >= 0)
static int IOSTouchLayout_Fine(const iosTouchCircle_t* c, const int* moving, const int* fixed, int n,
							   const iosTouchArea_t* a, float gap, float dx, float dy)
{
	for (int i = 0; i < n; i++) {
		if (!moving[i]) continue;
		iosTouchCircle_t m = { c[i].x + dx, c[i].y + dy, c[i].r };
		if (!IOSTouchLayout_Fits(&m, a)) return 0;
	}
	if (gap < 0.0f) return 1;
	for (int i = 0; i < n; i++) {
		if (!moving[i]) continue;
		float mx = c[i].x + dx, my = c[i].y + dy;
		for (int j = 0; j < n; j++) {
			if (moving[j] || !fixed[j]) continue;
			float ex = mx - c[j].x, ey = my - c[j].y, need = c[i].r + c[j].r + gap;
			if (ex * ex + ey * ey < need * need - 0.01f) return 0;
		}
	}
	return 1;
}

// the nearest move to (*dx, *dy) that is fine, in rings round it
static int IOSTouchLayout_Search(const iosTouchCircle_t* c, const int* moving, const int* fixed, int n,
								 const iosTouchArea_t* a, float gap, float* dx, float* dy)
{
	for (int k = 0; k * IOSTOUCHLAYOUT_STEP <= IOSTOUCHLAYOUT_SEARCH; k++) {
		float rad = k * IOSTOUCHLAYOUT_STEP;
		int m = k == 0 ? 1 : (int)ceilf(2.0f * (float)M_PI * rad / IOSTOUCHLAYOUT_STEP);
		// (each ring from straight down, the way a thumb drops, round)
		for (int s = 0; s < m; s++) {
			float ang = (float)M_PI * 0.5f + 2.0f * (float)M_PI * s / m;
			float tx = *dx + rad * cosf(ang), ty = *dy + rad * sinf(ang);
			if (IOSTouchLayout_Fine(c, moving, fixed, n, a, gap, tx, ty)) {
				*dx = tx;
				*dy = ty;
				return 1;
			}
		}
	}
	return 0;
}

int IOSTouchLayout_Settle(const iosTouchCircle_t* c, const int* moving, const int* fixed, int n,
						  const iosTouchArea_t* a, float gap, float* dx, float* dy)
{
	float tx = *dx, ty = *dy;
	if (IOSTouchLayout_Search(c, moving, fixed, n, a, gap, &tx, &ty)) {
		*dx = tx;
		*dy = ty;
		return 1;
	}
	// no room clear of the others: in the area at least
	tx = *dx;
	ty = *dy;
	if (gap >= 0.0f && IOSTouchLayout_Search(c, moving, fixed, n, a, -1.0f, &tx, &ty)) {
		*dx = tx;
		*dy = ty;
	}
	return 0;
}

static float IOSTouchLayout_Cut(float v)
{
	if (!isfinite(v)) return 0.0f;
	if (v > IOSTOUCHLAYOUT_SEARCH) return IOSTOUCHLAYOUT_SEARCH;
	if (v < -IOSTOUCHLAYOUT_SEARCH) return -IOSTOUCHLAYOUT_SEARCH;
	return v;
}

float IOSTouchLayout_ClampSize(float s)
{
	if (!isfinite(s) || s <= 0.0f) return 1.0f;
	if (s < IOSTOUCHLAYOUT_SIZE_MIN) return IOSTOUCHLAYOUT_SIZE_MIN;
	if (s > IOSTOUCHLAYOUT_SIZE_MAX) return IOSTOUCHLAYOUT_SIZE_MAX;
	return s;
}

float IOSTouchLayout_StepSize(float s)
{
	s = IOSTouchLayout_ClampSize(s);
	return IOSTouchLayout_ClampSize(roundf(s / IOSTOUCHLAYOUT_SIZE_STEP) * IOSTOUCHLAYOUT_SIZE_STEP);
}

int IOSTouchLayout_Resolve(iosTouchCircle_t* c, const int* shown, const int* free, const int* leader,
						   const int* order, int n, const iosTouchArea_t* a, float gap)
{
	int failed = 0;
	// placed[i]: where it is now counts (fixed, or laid out already)
	int placed[64], moving[64], fixed[64];
	float nudgeX[64], nudgeY[64];
	if (n > 64) n = 64;
	for (int i = 0; i < n; i++) {
		placed[i] = shown[i] && !free[i];
		nudgeX[i] = nudgeY[i] = 0.0f;
	}
	for (int k = 0; k < n; k++) {
		int i = order[k];
		if (i < 0 || i >= n || !shown[i] || !free[i]) continue;
		float dx = 0.0f, dy = 0.0f;
		int l = leader ? leader[i] : -1;
		if (l >= 0 && l < n && l != i) {
			dx = nudgeX[l];
			dy = nudgeY[l];
		}
		for (int j = 0; j < n; j++) {
			moving[j] = j == i;
			fixed[j] = j != i && placed[j];
		}
		float tx = dx, ty = dy;
		iosTouchCircle_t m = { c[i].x + dx, c[i].y + dy, c[i].r };
		int clear = IOSTouchLayout_Fits(&m, a);
		for (int j = 0; clear && j < n; j++) {
			if (!fixed[j]) continue;
			float ex = m.x - c[j].x, ey = m.y - c[j].y, need = m.r + c[j].r + gap;
			if (ex * ex + ey * ey < need * need - 0.01f) clear = 0;
		}
		if (!clear && !IOSTouchLayout_Settle(c, moving, fixed, n, a, gap, &tx, &ty)) failed++;
		c[i].x += tx;
		c[i].y += ty;
		nudgeX[i] = tx;
		nudgeY[i] = ty;
		placed[i] = 1;
	}
	return failed;
}

// one entry, "NAME:dx,dy" or "NAME:dx,dy,size" or "*:size"
static void IOSTouchLayout_Entry(char* entry, const char* const* names, int n, float* dx, float* dy,
								 float* size, float* all)
{
	char* colon = strchr(entry, ':');
	if (!colon) return;
	*colon = '\0';
	char* rest = colon + 1;
	if (strcmp(entry, "*") == 0) {
		char* e;
		float s = strtof(rest, &e);
		if (e != rest && *e == '\0' && all) *all = IOSTouchLayout_StepSize(s);
		return;
	}
	char* e1;
	float x = strtof(rest, &e1);
	if (e1 == rest || *e1 != ',') return;
	char* e2;
	float y = strtof(e1 + 1, &e2);
	if (e2 == e1 + 1) return;
	float s = 1.0f;
	if (*e2 == ',') {
		char* e3;
		s = strtof(e2 + 1, &e3);
		if (e3 == e2 + 1 || *e3 != '\0') return;
	} else if (*e2 != '\0') {
		return;
	}
	for (int i = 0; i < n; i++) {
		if (names[i] && names[i][0] && strcmp(names[i], entry) == 0) {
			dx[i] = IOSTouchLayout_Cut(x);
			dy[i] = IOSTouchLayout_Cut(y);
			if (size) size[i] = IOSTouchLayout_ClampSize(s);
			break;
		}
	}
}

void IOSTouchLayout_Parse(const char* text, const char* const* names, int n, float* dx, float* dy,
						  float* size, float* all)
{
	for (int i = 0; i < n; i++) {
		dx[i] = dy[i] = 0.0f;
		if (size) size[i] = 1.0f;
	}
	if (all) *all = 1.0f;
	if (!text) return;
	const char* p = text;
	while (*p) {
		const char* end = strchr(p, ';');
		size_t len = end ? (size_t)(end - p) : strlen(p);
		char entry[96];
		if (len < sizeof(entry)) {
			memcpy(entry, p, len);
			entry[len] = '\0';
			IOSTouchLayout_Entry(entry, names, n, dx, dy, size, all);
		}
		if (!end) break;
		p = end + 1;
	}
}

int IOSTouchLayout_Format(const char* const* names, int n, const float* dx, const float* dy,
						  const float* size, float all, char* out, int outSize)
{
	if (outSize <= 0) return -1;
	out[0] = '\0';
	int len = 0;
	for (int i = 0; i <= n; i++) {
		int k;
		if (i == n) {
			// every button's size, last
			float s = roundf(IOSTouchLayout_StepSize(all) * 100.0f) / 100.0f;
			if (s == 1.0f) break;
			k = snprintf(out + len, (size_t)(outSize - len), "%s*:%.2f", len ? ";" : "", s);
		} else {
			if (!names[i] || !names[i][0]) continue;
			// to a tenth of a point and a hundredth of the size; nothing for
			// one not moved or sized
			float x = roundf(IOSTouchLayout_Cut(dx[i]) * 10.0f) / 10.0f;
			float y = roundf(IOSTouchLayout_Cut(dy[i]) * 10.0f) / 10.0f;
			float s = size ? roundf(IOSTouchLayout_ClampSize(size[i]) * 100.0f) / 100.0f : 1.0f;
			if (x == 0.0f && y == 0.0f && s == 1.0f) continue;
			if (s == 1.0f) {
				k = snprintf(out + len, (size_t)(outSize - len), "%s%s:%.1f,%.1f", len ? ";" : "", names[i], x + 0.0f, y + 0.0f);
			} else {
				k = snprintf(out + len, (size_t)(outSize - len), "%s%s:%.1f,%.1f,%.2f", len ? ";" : "", names[i], x + 0.0f, y + 0.0f, s);
			}
		}
		if (k < 0 || k >= outSize - len) {
			out[len] = '\0';
			return -1;
		}
		len += k;
	}
	return len;
}

void IOSTouchLayout_Key(const char* prefix, float w, float h, char* out, int size)
{
	snprintf(out, (size_t)size, "%s_%dx%d", prefix, (int)lroundf(w), (int)lroundf(h));
}
