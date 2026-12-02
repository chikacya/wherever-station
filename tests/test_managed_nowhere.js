const assert = require("node:assert/strict");
const { INSTANCE_ROOT, buildNowhereEndpoint, buildVectorLink, planManagedNowhere, quoteEnvironment, versionAtLeast } = require("../tools/managed-nowhere");

const plan = planManagedNowhere({
  id: "test-node-0001", version: "v3.1.0", publicHost: "2001:db8::1", listenHost: "127.0.0.1",
  port: 52077, tcpPort: 52077, udpPort: 52077, key: "a".repeat(32), tls: 1,
 name: "🇯🇵 测试节点", client: "both", rate: 20, etar: 80,
});

assert.equal(plan.directory, `${INSTANCE_ROOT}/test-node-0001`);
assert.equal(plan.unitName, "proxy-console-nowhere@test-node-0001.service");
assert(plan.unit.includes("ExecStart=/var/lib/proxy-console/instances/test-node-0001/bin/nowhere ${NOWHERE_PORTAL}"));
assert(plan.clientLink.startsWith("nowhere://"));
assert(plan.clientLink.includes("@[2001:db8::1]:52077"));
assert.equal(plan.links.anywhere.length, 2);
assert.equal(plan.links.vector.length, 2);
assert(!plan.links.vector[0].uri.includes("mux="));
assert(plan.environment.includes("rate=20"));
assert(!plan.environment.includes("NOW_QUIC_MEMORY_PROFILE"));
assert(!plan.environment.includes("NOWHERE_POOL_VALUE"));
assert(!JSON.stringify(plan.summary).includes("key with spaces"));
assert.equal(quoteEnvironment('a"b\\c'), '"a\\"b\\\\c"');
assert(versionAtLeast("v2.0.2", 2, 0, 0));
assert(!versionAtLeast("v1.8.3", 2, 0, 0));
assert(buildVectorLink({ publicHost: "example.com", tcpPort: 52077, udpPort: 52077, key: "a".repeat(32), version: "v3.1.0" }).startsWith("vector://"));
assert.throws(() => buildVectorLink({ publicHost: "example.com", tcpPort: 52077, udpPort: 52077, key: "a".repeat(32), version: "v1.8.3" }), /NW3/);

const stable = planManagedNowhere({ id: "stable-cert-01", publicHost: "example.com", port: 52078, key: "a".repeat(32), certificateMode: "managed", tls: 2 });
assert.equal(stable.summary.certificateMode, "managed");
assert.equal(stable.summary.tls, 2);
assert(stable.environment.includes('NOWHERE_CERTIFICATE_MODE_VALUE="managed"'));
assert(stable.environment.includes('crt=%2Fvar%2Flib%2Fproxy-console%2Finstances%2Fstable-cert-01%2Fcertificates%2Fcertificate.pem'));

const extended = planManagedNowhere({ id: "extended-env-01", publicHost: "example.com", port: 52079, key: "a".repeat(32), extensionEnvironment: { NOWHERE_FUTURE_VALUE: "kept" } });
assert(extended.environment.includes('NOWHERE_FUTURE_VALUE="kept"'));

const carriers = planManagedNowhere({ id: "v2-test-node", version: "v3.1.0", publicHost: "example.com", listenHost: "0.0.0.0", port: 52080, tcpPort: 52080, udpPort: 52081, key: "a".repeat(32), name: "V2 test", client: "both", morph: 1, vectorMux: 0, transportMemoryProfile: "memory" });
assert.equal(carriers.summary.protocolGeneration, 3);
assert.equal(carriers.summary.wireProtocol, "nw3");
assert(carriers.environment.includes('NOWHERE_PORTAL="portal://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa@0.0.0.0/tcp:52080/udp:52081?tls=1&morph=1&out=direct"'));
assert(carriers.environment.includes('NOW_TRANSPORT_MEMORY_PROFILE="memory"'));
assert(carriers.links.anywhere[0].uri.includes('@example.com:52080?morph=1&net=tcp'));
assert.equal(buildNowhereEndpoint("example.com", { tcpPort: 52080, udpPort: 52080 }), "example.com:52080");
assert.equal(buildNowhereEndpoint("2001:db8::1", { tcpPort: 52080, udpPort: 0, tcpCarrier: "tcp6" }), "[2001:db8::1]/tcp6:52080");

assert.throws(() => planManagedNowhere({ id: "valid-id-0001", version: "v1.8.3", publicHost: "example.com", port: 52077, key: "a".repeat(32) }), /NW3/);
assert.throws(() => planManagedNowhere({ id: "valid-id-0001", version: "v4.0.0", publicHost: "example.com", port: 52077, key: "a".repeat(32) }), /NW3/);
assert.throws(() => planManagedNowhere({ id: "valid-id-0001", publicHost: "example.com", port: 443, key: "a".repeat(32) }), /port/);
assert.throws(() => planManagedNowhere({ id: "valid-id-0001", publicHost: "example.com", port: 52077, key: "a".repeat(32), telemetryInterval: "249ms" }), /telemetry/);

console.log("managed Nowhere NW3 planning tests passed (pure data; no host operations)");

const v220Input = { id: "v220-test-node", version: "v3.1.0", client: "both", publicHost: "example.com", port: 52084, key: "a".repeat(32) };
assert.throws(() => planManagedNowhere({ ...v220Input, key: "old-short-key" }), /32/);
assert.throws(() => planManagedNowhere({ ...v220Input, key: "A".repeat(64) }), /32/);
const dual = planManagedNowhere({ ...v220Input, dial4: "127.0.0.1", dial6: "::1", vectorSni: "tls.example.com", certificateFingerprintSha256: "b".repeat(64) });
assert(dual.environment.includes("dial4=127.0.0.1&dial6=%3A%3A1"));
assert(!dual.environment.includes("&dial="));
assert.equal(new URL(dual.links.vector[0].uri).searchParams.get("pin"), "b".repeat(64));
assert.equal(new URL(dual.links.anywhere[0].uri).searchParams.get("sni"), "tls.example.com");
assert(new URL(dual.links.anywhere[0].uri).searchParams.has("pin"));
assert.throws(() => planManagedNowhere({ ...v220Input, dial4: "::1" }), /family/);
assert.throws(() => planManagedNowhere({ ...v220Input, dial6: "127.0.0.1" }), /family/);
assert.throws(() => planManagedNowhere({ ...v220Input, dial4: "127.0.0.1", dial: "127.0.0.1" }), /不能/);
assert.throws(() => planManagedNowhere({ ...v220Input, version: "v2.1.2", dial4: "auto" }), /NW3/);
assert(planManagedNowhere({ ...v220Input, dial4: "auto" }).environment.includes("dial4=auto"));

assert.equal(planManagedNowhere(v220Input).version,'v3.1.0');
for (const n of [31,33,48,64,65]) assert.throws(() => planManagedNowhere({...v220Input,key:'a'.repeat(n)}),/32/);
assert.throws(()=>planManagedNowhere({...v220Input,version:'v2.2.1'}),/NW3/);

const aesInput = { id: "test-node-aes01", version: "v3.4.0", publicHost: "example.com",
  port: 2078, key: "a".repeat(32), morph: 1, cipher: "aes", client: "both" };
const aesPlan = planManagedNowhere(aesInput);
assert(aesPlan.environment.includes('NOWHERE_CIPHER_VALUE="aes"'));
assert(aesPlan.environment.includes("cipher=aes"));
for (const link of [...aesPlan.links.vector, ...aesPlan.links.anywhere]) {
  assert.equal(new URL(link.uri).searchParams.get("cipher"), "aes");
}
assert(!planManagedNowhere({ ...aesInput, cipher: "chacha" }).clientLink.includes("cipher="));
assert.throws(() => planManagedNowhere({ ...aesInput, version: "v3.2.0" }), /AES/);
assert.throws(() => planManagedNowhere({ ...aesInput, morph: 0 }), /AES/);

const corePlan = planManagedNowhere({ ...aesInput, version: "v3.5.0", grade: "core" });
const decode = require("../tools/nowhere-config").decodeNowhereConfig;
const envValues = Object.fromEntries(corePlan.environment.trim().split("\n").map(line => {
  const pivot = line.indexOf("=");
  return [line.slice(0, pivot), JSON.parse(line.slice(pivot + 1))];
}));
assert.equal(decode(envValues).grade, "core");
assert.equal(new URL(envValues.NOWHERE_PORTAL).searchParams.get("grade"), "core");
assert.equal(new URL(corePlan.links.anywhere[0].uri).searchParams.get("morph"), "1");
assert.equal(new URL(corePlan.links.anywhere[0].uri).searchParams.get("grade"), "core");
assert.equal(new URL(corePlan.links.vector[0].uri).searchParams.get("grade"), "core");
assert.equal(new URL(corePlan.links.vector[0].uri).searchParams.get("morph"), "1");
assert.throws(() => planManagedNowhere({ ...aesInput, grade: "core" }), /Core Morph/);
assert(!planManagedNowhere({ ...aesInput, version: "v3.5.0" }).clientLink.includes("grade="));
