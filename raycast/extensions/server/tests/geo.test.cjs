const assert = require("node:assert/strict");
const test = require("node:test");

test("country codes become flag emoji", async () => {
  const { flagOf } = await import("../src/geo.ts");
  assert.equal(flagOf("US"), "🇺🇸");
  assert.equal(flagOf("cn"), "🇨🇳");
  assert.equal(flagOf(""), "");
  assert.equal(flagOf("USA"), "");
});

test("LAN addresses include IPv4-mapped and scoped IPv6 spellings", async () => {
  const { isPrivateAddress } = await import("../src/geo.ts");
  for (const address of [
    "192.168.1.2",
    "10.0.0.5",
    "172.16.0.1",
    "172.31.255.254",
    "169.254.1.1",
    "100.64.0.1",
    "::ffff:192.168.1.2",
    "::FFFF:0a00:0005",
    "fd00::1",
    "fe80::1%en0",
    "febf::1",
  ]) {
    assert.equal(isPrivateAddress(address), true, address);
  }

  for (const address of ["172.32.0.1", "8.8.8.8", "2606:4700:4700::1111"]) {
    assert.equal(isPrivateAddress(address), false, address);
  }
});

test("only public unicast addresses reach the geolocation service", async (t) => {
  const { lookupGeo } = await import("../src/geo.ts");
  const fetch = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ success: true, country_code: "US" }),
  );
  for (const address of [
    "invalid",
    "0.0.0.0",
    "10.0.0.1",
    "100.127.255.255",
    "127.0.0.2",
    "192.0.2.1",
    "198.18.0.1",
    "198.51.100.1",
    "203.0.113.42",
    "224.0.0.1",
    "255.255.255.255",
    "::",
    "0:0:0:0:0:0:0:1",
    "::ffff:127.0.0.1",
    "::ffff:c0a8:1",
    "::ffff:8.8.8.8",
    "2001:2::1",
    "2001:db8::1",
    "2606:4700:4700::1111%en0",
    "3fff::1",
    "fc00::1",
    "fe80::1%en0",
    "febf::1",
    "ff02::1",
  ]) {
    assert.equal(await lookupGeo(address), undefined, address);
  }
  assert.equal(fetch.mock.callCount(), 0);

  for (const address of ["8.8.8.8", "2606:4700:4700::1111"]) {
    assert.equal((await lookupGeo(address)).countryCode, "US");
  }
  assert.equal(fetch.mock.callCount(), 2);
});

test("location responses are parsed and rejected", async () => {
  const { parseGeoResponse } = await import("../src/geo.ts");
  assert.deepEqual(
    parseGeoResponse({
      success: true,
      country_code: "US",
      city: "Example City",
      connection: { isp: "Example ISP" },
    }),
    { countryCode: "US", city: "Example City", isp: "Example ISP" },
  );
  assert.equal(
    parseGeoResponse({ success: false, message: "Reserved range" }),
    undefined,
  );
  assert.equal(
    parseGeoResponse({ success: true, country_code: "" }),
    undefined,
  );
  assert.equal(parseGeoResponse("not an object"), undefined);
});

test("addresses carry their flag and describe their location", async () => {
  const { describeLocation, formatAddress } = await import("../src/geo.ts");
  const publicInfo = {
    addresses: ["203.0.113.42"],
    private: false,
    geo: { countryCode: "US", city: "Example City", isp: "Example ISP" },
  };

  assert.equal(formatAddress(publicInfo), "🇺🇸 203.0.113.42");
  assert.equal(describeLocation(publicInfo), "Example City · Example ISP");

  assert.equal(
    formatAddress({ addresses: ["203.0.113.42"], private: false }),
    "203.0.113.42",
  );
  assert.equal(
    describeLocation({ addresses: ["203.0.113.42"], private: false }),
    "Unknown",
  );
  assert.equal(
    formatAddress({ addresses: ["192.168.1.2"], private: true }),
    "🏠 192.168.1.2",
  );
  assert.equal(
    describeLocation({ addresses: ["192.168.1.2"], private: true }),
    "Local network",
  );
  assert.equal(formatAddress({ addresses: [], private: false }), undefined);
});

test("loopback endpoints are distinct from LAN addresses", async () => {
  const { describeLocation, isPrivateAddress } = await import("../src/geo.ts");
  for (const address of [
    "::1",
    "0:0:0:0:0:0:0:1",
    "127.0.0.2",
    "::ffff:127.0.0.2",
    "::ffff:7f00:2",
  ]) {
    assert.equal(isPrivateAddress(address), true, address);
    assert.equal(
      describeLocation({ addresses: [address], private: true }),
      "Loopback",
    );
  }
});
