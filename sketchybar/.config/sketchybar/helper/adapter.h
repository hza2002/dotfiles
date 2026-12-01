#pragma once

#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/ps/IOPSKeys.h>
#include <IOKit/ps/IOPowerSources.h>
#include <stdbool.h>
#include <stdio.h>

enum battery_adapter_kind {
  BATTERY_ADAPTER_NONE,
  BATTERY_ADAPTER_WATTS,
  BATTERY_ADAPTER_PD,
};

static inline int battery_adapter_int(CFDictionaryRef details, CFStringRef key,
                                      int fallback) {
  CFNumberRef number = CFDictionaryGetValue(details, key);
  int value;
  if (!number || CFGetTypeID(number) != CFNumberGetTypeID() ||
      !CFNumberGetValue(number, kCFNumberIntType, &value)) return fallback;
  return value;
}

static inline enum battery_adapter_kind
battery_adapter_format(CFDictionaryRef details, char *brief, size_t brief_size,
                       char *detail, size_t detail_size) {
  CFStringRef description = CFDictionaryGetValue(details, CFSTR("Description"));
  bool pd = description && CFGetTypeID(description) == CFStringGetTypeID() &&
            CFStringCompare(description, CFSTR("pd charger"),
                            kCFCompareCaseInsensitive) == kCFCompareEqualTo;
  int selected_index = battery_adapter_int(details, CFSTR("UsbHvcHvcIndex"), -1);
  CFArrayRef menu = CFDictionaryGetValue(details, CFSTR("UsbHvcMenu"));
  if (pd && selected_index >= 0 && menu && CFGetTypeID(menu) == CFArrayGetTypeID()) {
    for (CFIndex i = 0; i < CFArrayGetCount(menu); ++i) {
      CFDictionaryRef option = CFArrayGetValueAtIndex(menu, i);
      if (CFGetTypeID(option) != CFDictionaryGetTypeID() ||
          battery_adapter_int(option, CFSTR("Index"), -1) != selected_index) continue;
      int millivolts = battery_adapter_int(option, CFSTR("MaxVoltage"), 0);
      int milliamps = battery_adapter_int(option, CFSTR("MaxCurrent"), 0);
      if (millivolts <= 0 || milliamps <= 0) break;
      double volts = millivolts / 1000.0;
      double amps = milliamps / 1000.0;
      double watts = volts * amps;
      snprintf(brief, brief_size, "USB-PD: %.0fW", watts);
      snprintf(detail, detail_size, "USB-PD: %.0fW · %gV×%gA", watts, volts, amps);
      return BATTERY_ADAPTER_PD;
    }
  }

  int watts = battery_adapter_int(details, CFSTR(kIOPSPowerAdapterWattsKey), 0);
  if (watts <= 0) return BATTERY_ADAPTER_NONE;
  snprintf(brief, brief_size, "适配器：%dW", watts);
  snprintf(detail, detail_size, "%s", brief);
  return BATTERY_ADAPTER_WATTS;
}

static inline enum battery_adapter_kind
battery_adapter_read(char *brief, size_t brief_size, char *detail, size_t detail_size) {
  CFDictionaryRef details = IOPSCopyExternalPowerAdapterDetails();
  if (!details) return BATTERY_ADAPTER_NONE;
  enum battery_adapter_kind kind =
    battery_adapter_format(details, brief, brief_size, detail, detail_size);
  CFRelease(details);
  return kind;
}
