import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { verifyToken } from "./auth.js";
import { TriggerCallRequestSchema, WireEnvelopeSchema } from "./protocol.js";
import { downsample48kTo16k, generateConnectChime48k, resampleTo48k } from "./webrtc/resample.js";

describe("bridge core helpers", () => {
  it("downsamples 48kHz to 16kHz at exact 3:1 ratio", () => {
    const input = new Int16Array(960);
    input.fill(3000);
    const out = downsample48kTo16k(input);
    assert.equal(out.length, 320);
    assert.equal(out[0], 3000);
    assert.equal(out[319], 3000);
  });

  it("upsamples 22050Hz to 48kHz cleanly", () => {
    const input = new Int16Array(2205);
    input.fill(1000);
    const out = resampleTo48k(input, 22050);
    assert.ok(out.length >= 4799 && out.length <= 4801);
    assert.equal(out[100], 1000);
  });

  it("generates non-empty connect chime", () => {
    const chime = generateConnectChime48k();
    assert.ok(chime.length > 5000);
  });

  it("validates wire envelope and trigger call request", () => {
    const env = WireEnvelopeSchema.parse({
      v: 1,
      type: "call.ring",
      ts: Date.now(),
      callId: "abc123",
      payload: { title: "Dentist site ready" },
    });
    assert.equal(env.type, "call.ring");

    // Regression test: Android kotlinx.serialization sends callId: null when encodeDefaults = true
    const envNullCallId = WireEnvelopeSchema.parse({
      v: 1,
      type: "auth.hello",
      ts: Date.now(),
      callId: null,
      payload: { token: "test" },
    });
    assert.equal(envNullCallId.type, "auth.hello");

    const req = TriggerCallRequestSchema.parse({
      callerName: "Jarvis",
      title: "Dentist clinic website ready",
      summary: "Built the landing page and booking form.",
      wait: true,
    });
    assert.equal(req.callerName, "Jarvis");
    assert.equal(req.urgency, "normal");
  });

  it("checks pairing token using constant-time equality", () => {
    assert.equal(verifyToken("abcd1234", "abcd1234"), true);
    assert.equal(verifyToken("abcd1234", "abcd1235"), false);
    assert.equal(verifyToken("abcd1234", "short"), false);
  });
});
