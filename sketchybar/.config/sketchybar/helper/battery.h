#pragma once
// Battery widget. Reads via IOKit IOPSCopyPowerSourcesInfo (microsecond
// cost) so we no longer fork pmset + awk/grep five times every tick.
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/ps/IOPSKeys.h>
#include <IOKit/ps/IOPowerSources.h>
#include "adapter.h"
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct battery {
  char command[512];
  int pct;
  int source;  // Last power event or baseline: -1 unknown, 0 battery, 1 AC.
  char brief[96];
  uint64_t hide_at;
  uint64_t retry_at;
};

static inline void battery_init(struct battery *b) {
  *b = (struct battery){ .pct = -1, .source = -1 };
}

static inline int battery_cf_int(CFDictionaryRef d, CFStringRef key, int def) {
  CFNumberRef n = (CFNumberRef)CFDictionaryGetValue(d, key);
  int v = def;
  if (n && CFGetTypeID(n) == CFNumberGetTypeID()) {
    CFNumberGetValue(n, kCFNumberIntType, &v);
  }
  return v;
}

static inline bool battery_cf_bool(CFDictionaryRef d, CFStringRef key) {
  CFBooleanRef b = (CFBooleanRef)CFDictionaryGetValue(d, key);
  return b && CFBooleanGetValue(b);
}

static inline bool battery_cf_str_equal(CFDictionaryRef d, CFStringRef key,
                                        CFStringRef target) {
  CFStringRef s = (CFStringRef)CFDictionaryGetValue(d, key);
  return s && CFStringCompare(s, target, 0) == kCFCompareEqualTo;
}

static inline const char *battery_icon_for(int pct) {
  if (pct >= 90) return getenv("BATTERY_100");
  if (pct >= 60) return getenv("BATTERY_75");
  if (pct >= 40) return getenv("BATTERY_50");
  if (pct >= 20) return getenv("BATTERY_25");
  return getenv("BATTERY_0");
}

// 6-tier HARD-only discharge gradient. BLUE is skipped (full battery
// reads healthy with AQUA).
static inline const char *battery_color_for(int pct) {
  if (pct >= 90) return getenv("AQUA_HARD");
  if (pct >= 70) return getenv("GREEN_HARD");
  if (pct >= 50) return getenv("YELLOW_HARD");
  if (pct >= 20) return getenv("ORANGE_HARD");
  if (pct >= 10) return getenv("RED_HARD");
  return getenv("PURPLE_HARD");
}

static inline bool battery_sample(int *pct_out, bool *ac_out, bool *charging_out) {
  CFTypeRef blob = IOPSCopyPowerSourcesInfo();
  if (!blob) return false;
  CFArrayRef list = IOPSCopyPowerSourcesList(blob);
  if (!list) { CFRelease(blob); return false; }

  int pct = -1;
  bool charging = false;
  bool on_ac = false;

  CFIndex n = CFArrayGetCount(list);
  for (CFIndex i = 0; i < n; i++) {
    CFDictionaryRef d = IOPSGetPowerSourceDescription(blob,
                          CFArrayGetValueAtIndex(list, i));
    if (!d) continue;
    int cur = battery_cf_int(d, CFSTR(kIOPSCurrentCapacityKey), -1);
    int max = battery_cf_int(d, CFSTR(kIOPSMaxCapacityKey), 100);
    if (cur >= 0 && max > 0) pct = (int)(100.0 * cur / max + 0.5);
    charging = battery_cf_bool(d, CFSTR(kIOPSIsChargingKey));
    on_ac = battery_cf_str_equal(d, CFSTR(kIOPSPowerSourceStateKey),
                                 CFSTR(kIOPSACPowerValue));
    break;
  }

  CFRelease(list);
  CFRelease(blob);

  if (pct < 0) return false;
  *pct_out = pct;
  *ac_out = on_ac;
  *charging_out = charging;
  return true;
}

static inline void battery_format_label(const struct battery *b, char *label, size_t size) {
  snprintf(label, size, "%02d%%%s%s", b->pct, b->brief[0] ? "  " : "", b->brief);
}

static inline void battery_event(struct battery *b, const char *sender,
                                 const char *info, uint64_t now,
                                 int pct, bool on_ac, bool charging) {
  bool reset = !strcmp(sender, "forced") || !strcmp(sender, "system_woke");
  bool power = !strcmp(sender, "power_source_change");
  int source = on_ac;
  if (power && !strcmp(info, "AC")) source = 1;
  if (power && !strcmp(info, "BATTERY")) source = 0;
  bool changed = power && b->source >= 0 && source != b->source;
  if (reset || power || b->source < 0) b->source = source;
  b->pct = pct;

  if (reset || changed) {
    b->brief[0] = 0;
    b->retry_at = b->hide_at = 0;
  }
  if (changed) {
    b->hide_at = now + (source ? 4000 : 2000);
    char detail[128];
    if (!source) {
      snprintf(b->brief, sizeof(b->brief), "电池供电");
    } else {
      enum battery_adapter_kind kind =
          battery_adapter_read(b->brief, sizeof(b->brief), detail, sizeof(detail));
      if (kind == BATTERY_ADAPTER_NONE) snprintf(b->brief, sizeof(b->brief), "已接入电源");
      if (kind != BATTERY_ADAPTER_PD) b->retry_at = now + 500;
    }
  }

  bool plugged = power ? source : (source || charging);
  const char *icon = plugged ? getenv("BATTERY_CHARGING") : battery_icon_for(pct);
  const char *color = plugged ? getenv("AQUA_HARD") : battery_color_for(pct);
  char label[128];
  battery_format_label(b, label, sizeof(label));
  snprintf(b->command, sizeof(b->command),
           "%s--set battery icon=%s icon.color=%s label=\"%s\"%s",
           changed ? "--animate tanh 30 " : "", icon && *icon ? icon : "?",
           color && *color ? color : "0xffffffff", label,
           (reset || changed) ? " popup.drawing=off --set battery.adapter drawing=off" : "");
}

// Called only when the Mach loop has an armed deadline. A newer event
// replaces both deadlines before the loop waits again.
static inline void battery_tick(struct battery *b, uint64_t now) {
  b->command[0] = 0;
  if (!b->hide_at) return;
  if (now >= b->hide_at) {
    b->retry_at = b->hide_at = 0;
    b->brief[0] = 0;
  } else if (b->retry_at && now >= b->retry_at) {
    b->retry_at = 0;
    char brief[sizeof(b->brief)], detail[128];
    if (!battery_adapter_read(brief, sizeof(brief), detail, sizeof(detail)) ||
        !strcmp(brief, b->brief)) return;
    snprintf(b->brief, sizeof(b->brief), "%s", brief);
  } else {
    return;
  }
  char label[128];
  battery_format_label(b, label, sizeof(label));
  snprintf(b->command, sizeof(b->command), "--animate tanh 30 --set battery label=\"%s\"", label);
}
