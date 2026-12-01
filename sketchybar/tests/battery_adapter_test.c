#include "../.config/sketchybar/helper/adapter.h"
#include <assert.h>
#include <string.h>

static void check(const char *properties, enum battery_adapter_kind expected_kind,
                  const char *expected_brief, const char *expected_detail) {
  char xml[2048];
  snprintf(xml, sizeof(xml), "<plist version=\"1.0\"><dict>%s</dict></plist>",
           properties);
  CFDataRef data = CFDataCreate(NULL, (const UInt8 *)xml, strlen(xml));
  CFPropertyListRef details = CFPropertyListCreateWithData(
    NULL, data, kCFPropertyListImmutable, NULL, NULL);
  CFRelease(data);
  assert(details && CFGetTypeID(details) == CFDictionaryGetTypeID());

  char brief[128] = "";
  char detail[128] = "";
  assert(battery_adapter_format(details, brief, sizeof(brief),
                                detail, sizeof(detail)) == expected_kind);
  if (expected_brief) {
    assert(strcmp(brief, expected_brief) == 0);
    assert(strcmp(detail, expected_detail) == 0);
  }
  CFRelease(details);
}

int main(void) {
  check("<key>Description</key><string>pd charger</string>"
        "<key>Watts</key><integer>100</integer>"
        "<key>UsbHvcHvcIndex</key><integer>4</integer>"
        "<key>UsbHvcMenu</key><array><dict>"
          "<key>Index</key><integer>4</integer>"
          "<key>MaxVoltage</key><integer>20000</integer>"
          "<key>MaxCurrent</key><integer>3250</integer>"
        "</dict></array>",
        BATTERY_ADAPTER_PD, "USB-PD: 65W", "USB-PD: 65W · 20V×3.25A");

  check("<key>Description</key><string>pd charger</string>"
        "<key>Watts</key><integer>65</integer>"
        "<key>UsbHvcHvcIndex</key><integer>4</integer>"
        "<key>UsbHvcMenu</key><array><dict>"
          "<key>Index</key><integer>0</integer>"
          "<key>MaxVoltage</key><integer>5000</integer>"
          "<key>MaxCurrent</key><integer>3000</integer>"
        "</dict></array>",
        BATTERY_ADAPTER_WATTS, "适配器：65W", "适配器：65W");

  check("<key>Description</key><array/>"
        "<key>Watts</key><string>65</string>", BATTERY_ADAPTER_NONE, NULL, NULL);
  puts("battery adapter tests passed");
  return 0;
}
