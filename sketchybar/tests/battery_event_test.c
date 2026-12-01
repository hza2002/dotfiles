#include <assert.h>
#include "adapter.h"

static unsigned int adapter_reads;
static enum battery_adapter_kind adapter_kind;

static enum battery_adapter_kind
fake_adapter_read(char *brief, size_t brief_size, char *detail, size_t detail_size) {
  adapter_reads++;
  if (adapter_kind == BATTERY_ADAPTER_PD) {
    snprintf(brief, brief_size, "USB-PD: 65W");
    snprintf(detail, detail_size, "USB-PD: 65W · 20V×3.25A");
  } else if (adapter_kind == BATTERY_ADAPTER_WATTS) {
    snprintf(brief, brief_size, "适配器：65W");
    snprintf(detail, detail_size, "适配器：65W");
  }
  return adapter_kind;
}

#define battery_adapter_read fake_adapter_read
#include "battery.h"
#undef battery_adapter_read

static void expect_ordinary(const struct battery *b) {
  assert(!b->brief[0]);
  assert(!b->hide_at && !b->retry_at);
  assert(!strstr(b->command, "--animate"));
}

static void test_idle_and_startup(void) {
  struct battery b;
  battery_init(&b);
  battery_event(&b, "forced", "", 1000, 7, true, false);
  expect_ordinary(&b);
  assert(b.source == 1);
  assert(strstr(b.command, "label=\"07%\""));

  battery_event(&b, "routine", "", 2000, 8, true, false);
  expect_ordinary(&b);
  battery_event(&b, "power_source_change", "AC", 3000, 8, true, false);
  expect_ordinary(&b);
  battery_event(&b, "system_woke", "", 4000, 8, false, false);
  expect_ordinary(&b);
  assert(b.source == 0);
  battery_tick(&b, 5000);
  assert(!b.command[0] && adapter_reads == 0);
}

static void test_rapid_switches(void) {
  struct battery b;
  battery_init(&b);
  battery_event(&b, "forced", "", 1000, 78, false, false);
  battery_event(&b, "routine", "", 1500, 78, true, true);
  expect_ordinary(&b);

  battery_event(&b, "power_source_change", "AC", 2000, 78, false, false);
  assert(strstr(b.command, "--animate tanh 30"));
  assert(strstr(b.command, "icon=charging "));
  assert(strstr(b.command, "label=\"78%  已接入电源\""));
  assert(b.retry_at == 2500 && b.hide_at == 6000);
  assert(adapter_reads == 1);

  battery_event(&b, "routine", "", 2100, 79, true, true);
  assert(strstr(b.command, "label=\"79%  已接入电源\""));
  assert(!strstr(b.command, "--animate"));
  assert(adapter_reads == 1);
  battery_event(&b, "power_source_change", "AC", 2150, 79, true, true);
  assert(b.retry_at == 2500 && b.hide_at == 6000);
  assert(adapter_reads == 1);

  battery_event(&b, "power_source_change", "BATTERY", 2200, 79, true, true);
  assert(strstr(b.command, "icon=battery75 "));
  assert(strstr(b.command, "label=\"79%  电池供电\""));
  assert(strstr(b.command, "popup.drawing=off"));
  assert(!b.retry_at && b.hide_at == 4200);
  battery_tick(&b, 2500);
  assert(adapter_reads == 1 && !b.command[0]);

  adapter_kind = BATTERY_ADAPTER_PD;
  battery_event(&b, "power_source_change", "AC", 2700, 79, true, false);
  assert(strstr(b.command, "label=\"79%  USB-PD: 65W\""));
  assert(adapter_reads == 2 && !b.retry_at && b.hide_at == 6700);
  battery_tick(&b, 4200);
  assert(!b.command[0]);
  battery_tick(&b, 6700);
  assert(strstr(b.command, "--animate tanh 30"));
  assert(strstr(b.command, "label=\"79%\""));
  assert(!b.hide_at && !b.retry_at);
}

static void test_retry_and_reset(void) {
  struct battery b;
  battery_init(&b);
  adapter_reads = 0;
  adapter_kind = BATTERY_ADAPTER_WATTS;
  battery_event(&b, "forced", "", 1000, 78, false, false);
  battery_event(&b, "power_source_change", "AC", 2000, 78, true, false);
  assert(strstr(b.command, "label=\"78%  适配器：65W\""));
  battery_tick(&b, 2499);
  assert(!b.command[0] && adapter_reads == 1);
  adapter_kind = BATTERY_ADAPTER_PD;
  battery_tick(&b, 2500);
  assert(strstr(b.command, "label=\"78%  USB-PD: 65W\""));
  assert(adapter_reads == 2 && !b.retry_at && b.hide_at == 6000);
  battery_tick(&b, 2501);
  assert(!b.command[0] && adapter_reads == 2);
  battery_event(&b, "system_woke", "", 2600, 78, true, false);
  expect_ordinary(&b);
  assert(b.source == 1 && adapter_reads == 2);

  adapter_kind = BATTERY_ADAPTER_WATTS;
  battery_event(&b, "power_source_change", "BATTERY", 3000, 78, false, false);
  battery_event(&b, "power_source_change", "AC", 4000, 78, true, false);
  adapter_kind = BATTERY_ADAPTER_NONE;
  battery_tick(&b, 4500);
  assert(!b.command[0] && adapter_reads == 4);
  assert(!strcmp(b.brief, "适配器：65W"));
  assert(!b.retry_at && b.hide_at == 8000);
  battery_tick(&b, 4700);
  assert(!b.command[0] && adapter_reads == 4);
  battery_event(&b, "forced", "", 5000, 78, true, false);
  expect_ordinary(&b);
  assert(adapter_reads == 4);

  battery_event(&b, "power_source_change", "BATTERY", 6000, 78, false, false);
  battery_event(&b, "power_source_change", "AC", 7000, 78, true, false);
  battery_tick(&b, 11000);
  assert(strstr(b.command, "label=\"78%\""));
  assert(adapter_reads == 5 && !b.hide_at && !b.retry_at);
}

int main(void) {
  assert(setenv("BATTERY_CHARGING", "charging", 1) == 0);
  assert(setenv("BATTERY_75", "battery75", 1) == 0);
  test_idle_and_startup();
  test_rapid_switches();
  test_retry_and_reset();
  puts("ok - battery notifications, retries and expiration");
}
