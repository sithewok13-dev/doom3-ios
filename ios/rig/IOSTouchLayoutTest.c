/*
 * Tests for MOVE BUTTONS' plain C part (ios/IOSTouchLayout.c), off the phone:
 *
 *   cc -std=c99 -Wall -Wextra -O2 -I ios ios/IOSTouchLayout.c \
 *      ios/rig/IOSTouchLayoutTest.c -lm -o /tmp/layouttest && /tmp/layouttest
 *
 * (from the repository's top). Prints each check and exits 1 if any fails.
 */

#include "IOSTouchLayout.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static int failures, checks;

#define CHECK(cond, ...) do { \
	checks++; \
	if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
} while (0)

// an iPhone 14 Pro-ish screen in landscape: 852 x 393, insets 59 / 59 / 0 / 21
static iosTouchArea_t Phone(void)
{
	iosTouchArea_t a = { 852.0f, 393.0f, 59.0f, 59.0f, 0.0f, 21.0f, 8.0f, 16.0f, 70.0f, 30.0f };
	return a;
}

static float Dist(const iosTouchCircle_t* a, const iosTouchCircle_t* b, float dx, float dy)
{
	return hypotf(a->x + dx - b->x, a->y + dy - b->y);
}

static void TestFits(void)
{
	iosTouchArea_t a = Phone();
	// FIRE where the layout puts it: 16 from the right edge, near the bottom
	iosTouchCircle_t fire = { 852.0f - 16.0f - 42.0f, 393.0f - 21.0f - 8.0f - 58.0f + 8.0f, 42.0f };
	CHECK(IOSTouchLayout_Fits(&fire, &a), "FIRE's normal place fits");
	// the top row's first button
	iosTouchCircle_t next = { 59.0f + 8.0f + 22.0f, 8.0f + 22.0f, 22.0f };
	CHECK(IOSTouchLayout_Fits(&next, &a), "NEXT WPN's normal place fits");
	// top left corner, past the safe area: no
	iosTouchCircle_t corner = { 16.0f + 22.0f, 8.0f + 22.0f, 22.0f };
	CHECK(!IOSTouchLayout_Fits(&corner, &a), "the top corner is kept clear");
	// level with the Dynamic Island at the edge: no
	iosTouchCircle_t island = { 16.0f + 22.0f, 393.0f * 0.5f, 22.0f };
	CHECK(!IOSTouchLayout_Fits(&island, &a), "the Dynamic Island's band is kept clear");
	// lower left, near the edge, out of the band: yes
	iosTouchCircle_t low = { 16.0f + 22.0f, 393.0f - 21.0f - 8.0f - 22.0f, 22.0f };
	CHECK(IOSTouchLayout_Fits(&low, &a), "low by the edge fits, as the FIRE cluster");
	// over the home indicator: no
	iosTouchCircle_t home = { 426.0f, 393.0f - 20.0f, 22.0f };
	CHECK(!IOSTouchLayout_Fits(&home, &a), "the home indicator is kept clear");
	// off the top: no
	iosTouchCircle_t up = { 426.0f, 10.0f, 22.0f };
	CHECK(!IOSTouchLayout_Fits(&up, &a), "the top margin is kept");
}

static void TestSettleClear(void)
{
	iosTouchArea_t a = Phone();
	// two buttons: dropping the first right onto the second moves it clear
	iosTouchCircle_t c[2] = { { 200.0f, 200.0f, 22.0f }, { 400.0f, 300.0f, 22.0f } };
	int moving[2] = { 1, 0 }, fixed[2] = { 0, 1 };
	float dx = 200.0f, dy = 100.0f;	// straight onto the second
	int ok = IOSTouchLayout_Settle(c, moving, fixed, 2, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	CHECK(ok, "room found next to the other");
	float d = Dist(&c[0], &c[1], dx, dy);
	CHECK(d >= 22.0f + 22.0f + IOSTOUCHLAYOUT_GAP - 0.05f, "at least 4 pt apart (%.2f)", d);
	CHECK(d <= 22.0f + 22.0f + IOSTOUCHLAYOUT_GAP + 2.5f, "and only just moved off (%.2f)", d);
	iosTouchCircle_t m = { c[0].x + dx, c[0].y + dy, c[0].r };
	CHECK(IOSTouchLayout_Fits(&m, &a), "still in the area");

	// a drop already clear stays exactly where it was
	dx = 50.0f; dy = 10.0f;
	ok = IOSTouchLayout_Settle(c, moving, fixed, 2, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	CHECK(ok && dx == 50.0f && dy == 10.0f, "a clear drop isn't moved (%.1f, %.1f)", dx, dy);
}

static void TestSettleArea(void)
{
	iosTouchArea_t a = Phone();
	// dropped off the bottom right: pulled back in, as near as can be
	iosTouchCircle_t c[1] = { { 400.0f, 200.0f, 30.0f } };
	int moving[1] = { 1 }, fixed[1] = { 0 };
	float dx = 600.0f, dy = 300.0f;
	IOSTouchLayout_Settle(c, moving, fixed, 1, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	iosTouchCircle_t m = { c[0].x + dx, c[0].y + dy, c[0].r };
	CHECK(IOSTouchLayout_Fits(&m, &a), "pulled back into the area (%.1f, %.1f)", m.x, m.y);
	CHECK(fabsf(m.x + m.r - (852.0f - 16.0f)) < 2.5f && fabsf(m.y + m.r - (393.0f - 29.0f)) < 2.5f,
		  "into the bottom right corner of it (%.1f, %.1f)", m.x, m.y);

	// a group (FIRE and an arc button) dragged left: all of it kept in
	iosTouchCircle_t g[3] = { { 700.0f, 300.0f, 42.0f }, { 585.0f, 300.0f, 30.0f }, { 100.0f, 100.0f, 22.0f } };
	int gm[3] = { 1, 1, 0 }, gf[3] = { 0, 0, 1 };
	dx = -640.0f; dy = 0.0f;
	IOSTouchLayout_Settle(g, gm, gf, 3, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	iosTouchCircle_t g0 = { g[0].x + dx, g[0].y + dy, g[0].r }, g1 = { g[1].x + dx, g[1].y + dy, g[1].r };
	CHECK(IOSTouchLayout_Fits(&g0, &a) && IOSTouchLayout_Fits(&g1, &a), "the whole group kept in");
	CHECK(fabsf(g1.x - g1.r - 16.0f) < 2.5f, "against the left edge (%.1f)", g1.x - g1.r);
	CHECK(fabsf((g0.x - g1.x) - 115.0f) < 0.01f, "the group keeps its shape");
}

static void TestSettleNoRoom(void)
{
	// a tiny screen with a button filling it: no room clear, but in the area
	iosTouchArea_t a = { 120.0f, 120.0f, 0, 0, 0, 0, 8.0f, 8.0f, 0.0f, 0.0f };
	iosTouchCircle_t c[2] = { { 60.0f, 60.0f, 20.0f }, { 60.0f, 60.0f, 40.0f } };
	int moving[2] = { 1, 0 }, fixed[2] = { 0, 1 };
	float dx = 0.0f, dy = 0.0f;
	int ok = IOSTouchLayout_Settle(c, moving, fixed, 2, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	iosTouchCircle_t m = { c[0].x + dx, c[0].y + dy, c[0].r };
	CHECK(!ok, "no room reported");
	CHECK(IOSTouchLayout_Fits(&m, &a), "but kept in the area");
}

static void TestText(void)
{
	static const char* const names[5] = { "FIRE", "JUMP", "", "NEXTWPN", "SAVE" };
	float dx[5] = { 12.34f, 0.0f, 5.0f, -100.0f, 0.0f }, dy[5] = { -30.0f, 0.0f, 5.0f, 0.04f, 0.0f };
	char text[256];
	int len = IOSTouchLayout_Format(names, 5, dx, dy, NULL, 1.0f, text, sizeof(text));
	CHECK(len > 0 && strcmp(text, "FIRE:12.3,-30.0;NEXTWPN:-100.0,0.0") == 0, "formatted: \"%s\"", text);

	float px[5], py[5];
	IOSTouchLayout_Parse(text, names, 5, px, py, NULL, NULL);
	CHECK(fabsf(px[0] - 12.3f) < 0.001f && fabsf(py[0] + 30.0f) < 0.001f, "FIRE read back");
	CHECK(px[1] == 0.0f && py[1] == 0.0f && px[2] == 0.0f && px[4] == 0.0f, "the others zero");
	CHECK(fabsf(px[3] + 100.0f) < 0.001f && py[3] == 0.0f, "NEXTWPN read back");

	// nothing moved: empty
	float zx[5] = { 0 }, zy[5] = { 0 };
	len = IOSTouchLayout_Format(names, 5, zx, zy, NULL, 1.0f, text, sizeof(text));
	CHECK(len == 0 && text[0] == '\0', "nothing moved, no text");

	// too small a buffer
	char tiny[8];
	CHECK(IOSTouchLayout_Format(names, 5, dx, dy, NULL, 1.0f, tiny, sizeof(tiny)) == -1 && tiny[0] == '\0', "too small: -1, empty");

	// junk, unknown names, bad numbers, huge values
	IOSTouchLayout_Parse("garbage;FOO:1,2;JUMP:3;SAVE:4,5x;FIRE:1e9,-7;NEXTWPN:nan,2;;:1,1", names, 5, px, py, NULL, NULL);
	CHECK(px[1] == 0.0f && py[1] == 0.0f, "JUMP without a y skipped");
	CHECK(px[4] == 0.0f && py[4] == 0.0f, "SAVE with junk after skipped");
	CHECK(px[0] == IOSTOUCHLAYOUT_SEARCH && py[0] == -7.0f, "a huge offset cut (%.1f)", px[0]);
	CHECK(px[3] == 0.0f && py[3] == 2.0f, "a NaN read as zero");
	IOSTouchLayout_Parse(NULL, names, 5, px, py, NULL, NULL);
	CHECK(px[0] == 0.0f && py[3] == 0.0f, "no text: all zero");

	char key[64];
	IOSTouchLayout_Key("iosTouchButtonOffsets", 852.4f, 392.6f, key, sizeof(key));
	CHECK(strcmp(key, "iosTouchButtonOffsets_852x393") == 0, "key \"%s\"", key);
}


// sizes: the range, the slider's steps
static void TestSizes(void)
{
	CHECK(IOSTouchLayout_ClampSize(0.5f) == IOSTOUCHLAYOUT_SIZE_MIN, "70%% at least");
	CHECK(IOSTouchLayout_ClampSize(2.0f) == IOSTOUCHLAYOUT_SIZE_MAX, "150%% at most");
	CHECK(IOSTouchLayout_ClampSize(NAN) == 1.0f && IOSTouchLayout_ClampSize(0.0f) == 1.0f, "NaN or none: 100%%");
	CHECK(IOSTouchLayout_ClampSize(1.23f) == 1.23f, "a pinch's size kept as it is");
	CHECK(fabsf(IOSTouchLayout_StepSize(1.12f) - 1.10f) < 0.001f, "the slider to 5%% steps (%.3f)", IOSTouchLayout_StepSize(1.12f));
	CHECK(fabsf(IOSTouchLayout_StepSize(1.13f) - 1.15f) < 0.001f, "and up (%.3f)", IOSTouchLayout_StepSize(1.13f));
	CHECK(IOSTouchLayout_StepSize(0.66f) == IOSTOUCHLAYOUT_SIZE_MIN && IOSTouchLayout_StepSize(9.0f) == IOSTOUCHLAYOUT_SIZE_MAX, "the slider's ends");
}

// a bigger button fits less: pushed in from an edge
static void TestFitsBigger(void)
{
	iosTouchArea_t a = Phone();
	float r = 42.0f;
	iosTouchCircle_t fire = { 852.0f - 16.0f - r, 393.0f - 21.0f - 8.0f - r, r };
	CHECK(IOSTouchLayout_Fits(&fire, &a), "FIRE at 100%% against the corner fits");
	iosTouchCircle_t big = fire;
	big.r = r * 1.5f;
	CHECK(!IOSTouchLayout_Fits(&big, &a), "at 150%% in the same place it doesn't");
	int moving[1] = { 1 }, fixed[1] = { 0 };
	float dx = 0.0f, dy = 0.0f;
	IOSTouchLayout_Settle(&big, moving, fixed, 1, &a, IOSTOUCHLAYOUT_GAP, &dx, &dy);
	iosTouchCircle_t m = { big.x + dx, big.y + dy, big.r };
	CHECK(IOSTouchLayout_Fits(&m, &a), "pushed in, it fits (%.1f, %.1f)", m.x, m.y);
	// (up the 21 pt it grew; across that and into the safe area too, as it
	// now reaches the Dynamic Island's band)
	CHECK(fabsf(dy + 21.0f) < 2.5f && fabsf(dx + 21.0f + 43.0f) < 2.5f, "pushed in the least it takes (%.1f, %.1f)", dx, dy);

	// smaller: the same place still fits
	iosTouchCircle_t small = fire;
	small.r = r * 0.7f;
	CHECK(IOSTouchLayout_Fits(&small, &a), "at 70%% it fits where it was");
}

// laid out with sizes: nudged clear of each other, the least it takes
static void TestResolve(void)
{
	iosTouchArea_t a = Phone();
	// the top row's right end: SAVE, LOAD, MENU 50 apart, MENU fixed
	float right = 852.0f - 59.0f - 8.0f;
	iosTouchCircle_t c[3] = { { right - 22.0f - 100.0f, 30.0f, 22.0f * 1.5f },	// SAVE at 150%
							  { right - 22.0f - 50.0f, 30.0f, 22.0f * 1.5f },	// LOAD at 150%
							  { right - 22.0f, 30.0f, 22.0f } };				// MENU, as it is
	int shown[3] = { 1, 1, 1 }, isFree[3] = { 1, 1, 0 }, order[3] = { 1, 0, 2 };
	// (they're too high for 150%: the top margin pushes them down too)
	int failed = IOSTouchLayout_Resolve(c, shown, isFree, NULL, order, 3, &a, IOSTOUCHLAYOUT_GAP);
	CHECK(failed == 0, "room for all");
	CHECK(c[2].x == right - 22.0f && c[2].y == 30.0f, "MENU not moved");
	float d01 = hypotf(c[0].x - c[1].x, c[0].y - c[1].y), d12 = hypotf(c[1].x - c[2].x, c[1].y - c[2].y);
	CHECK(d12 >= 33.0f + 22.0f + IOSTOUCHLAYOUT_GAP - 0.05f, "LOAD 4 pt from MENU (%.2f)", d12);
	CHECK(d01 >= 33.0f + 33.0f + IOSTOUCHLAYOUT_GAP - 0.05f, "SAVE 4 pt from LOAD (%.2f)", d01);
	CHECK(d12 <= 33.0f + 22.0f + IOSTOUCHLAYOUT_GAP + 2.5f, "LOAD only just moved off (%.2f)", d12);
	for (int i = 0; i < 2; i++) CHECK(IOSTouchLayout_Fits(&c[i], &a), "button %d in the area (%.1f, %.1f)", i, c[i].x, c[i].y);
	CHECK(c[1].y - c[1].r >= 8.0f - 0.05f, "kept under the top margin (%.1f)", c[1].y - c[1].r);

	// not changed: left exactly as the layout had it, even close
	iosTouchCircle_t d[2] = { { 300.0f, 200.0f, 22.0f }, { 340.0f, 200.0f, 22.0f } };
	int dShown[2] = { 1, 1 }, dFree[2] = { 0, 0 }, dOrder[2] = { 0, 1 };
	IOSTouchLayout_Resolve(d, dShown, dFree, NULL, dOrder, 2, &a, IOSTOUCHLAYOUT_GAP);
	CHECK(d[0].x == 300.0f && d[1].x == 340.0f, "unchanged buttons stay put");

	// hidden ones don't count
	iosTouchCircle_t h[2] = { { 300.0f, 200.0f, 30.0f }, { 320.0f, 200.0f, 22.0f } };
	int hShown[2] = { 1, 0 }, hFree[2] = { 1, 0 };
	IOSTouchLayout_Resolve(h, hShown, hFree, NULL, dOrder, 2, &a, IOSTOUCHLAYOUT_GAP);
	CHECK(h[0].x == 300.0f && h[0].y == 200.0f, "a hidden button is no obstacle");

	// FIRE at 150% in the corner: pushed in, and its arc button with it
	float r = 42.0f * 1.5f;
	iosTouchCircle_t f[2] = { { 852.0f - 16.0f - 42.0f, 393.0f - 29.0f - 42.0f, r },
							  { 852.0f - 16.0f - 42.0f - 115.0f, 393.0f - 29.0f - 42.0f, 30.0f } };
	int fShown[2] = { 1, 1 }, fFree[2] = { 1, 1 }, fLeader[2] = { -1, 0 };
	float gap0 = f[0].x - f[1].x;
	IOSTouchLayout_Resolve(f, fShown, fFree, fLeader, dOrder, 2, &a, IOSTOUCHLAYOUT_GAP);
	CHECK(IOSTouchLayout_Fits(&f[0], &a), "big FIRE in the area");
	CHECK(fabsf((f[0].x - f[1].x) - gap0) < 0.01f, "its arc moved as far with it (%.1f)", f[0].x - f[1].x);
}

// build 49's text (no sizes) and the new one
static void TestSizeText(void)
{
	static const char* const names[4] = { "FIRE", "JUMP", "SAVE", "CAMERA" };
	float px[4], py[4], ps[4], all = 0.0f;
	// as build 49 kept it
	IOSTouchLayout_Parse("FIRE:12.3,-30.0;SAVE:-100.0,0.0", names, 4, px, py, ps, &all);
	CHECK(fabsf(px[0] - 12.3f) < 0.001f && fabsf(px[2] + 100.0f) < 0.001f, "build 49's moves read");
	CHECK(ps[0] == 1.0f && ps[1] == 1.0f && ps[2] == 1.0f && ps[3] == 1.0f && all == 1.0f, "as 100%%");

	float dx[4] = { 12.3f, 0.0f, 0.0f, 0.0f }, dy[4] = { -30.0f, 0.0f, 0.0f, 0.0f };
	float s[4] = { 1.0f, 1.25f, 1.0f, 0.7f };
	char text[256];
	int len = IOSTouchLayout_Format(names, 4, dx, dy, s, 1.15f, text, sizeof(text));
	CHECK(len > 0 && strcmp(text, "FIRE:12.3,-30.0;JUMP:0.0,0.0,1.25;CAMERA:0.0,0.0,0.70;*:1.15") == 0, "formatted: \"%s\"", text);
	IOSTouchLayout_Parse(text, names, 4, px, py, ps, &all);
	CHECK(fabsf(ps[1] - 1.25f) < 0.001f && fabsf(ps[3] - 0.7f) < 0.001f && ps[0] == 1.0f && ps[2] == 1.0f, "sizes read back");
	CHECK(fabsf(all - 1.15f) < 0.001f, "every button's size read back (%.3f)", all);
	CHECK(fabsf(px[0] - 12.3f) < 0.001f && px[1] == 0.0f, "moves read back with them");
	// only the slider moved
	float z[4] = { 0 }, one[4] = { 1, 1, 1, 1 };
	len = IOSTouchLayout_Format(names, 4, z, z, one, 0.8f, text, sizeof(text));
	CHECK(strcmp(text, "*:0.80") == 0, "only the slider: \"%s\"", text);
	// reset: everything at default, no text
	len = IOSTouchLayout_Format(names, 4, z, z, one, 1.0f, text, sizeof(text));
	CHECK(len == 0 && text[0] == '\0', "reset: no text");
	// sizes out of range kept in it, bad ones skipped, NULL sizes allowed
	IOSTouchLayout_Parse("FIRE:1,2,9;JUMP:3,4,0.1;SAVE:5,6,x;CAMERA:7,8,1.2,3;*:5", names, 4, px, py, ps, &all);
	CHECK(ps[0] == IOSTOUCHLAYOUT_SIZE_MAX && ps[1] == IOSTOUCHLAYOUT_SIZE_MIN, "sizes kept in range");
	CHECK(px[2] == 0.0f && ps[2] == 1.0f && px[3] == 0.0f && ps[3] == 1.0f, "bad sizes skip the entry");
	CHECK(all == IOSTOUCHLAYOUT_SIZE_MAX, "the slider kept in range");
	IOSTouchLayout_Parse("FIRE:1,2,1.3;*:1.2", names, 4, px, py, NULL, NULL);
	CHECK(px[0] == 1.0f && py[0] == 2.0f, "read without sizes");
}

int main(void)
{
	TestFits();
	TestSettleClear();
	TestSettleArea();
	TestSettleNoRoom();
	TestText();
	TestSizes();
	TestFitsBigger();
	TestResolve();
	TestSizeText();
	printf("%d checks, %d failed\n", checks, failures);
	return failures ? 1 : 0;
}
