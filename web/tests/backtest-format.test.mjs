import test from "node:test";
import assert from "node:assert/strict";
import { formatStrategy } from "../lib/backtest-format.js";

const crossings = { invested: 500, ending_value: 533.6498517947881 };

test("ending values round half cents up", () => {
  assert.equal(formatStrategy({ ...crossings, ending_value: 1123.445 }, crossings).ending, "$1,123.45");
});

test("a positive return can finish below crossings", () => {
  const row = { invested: 500, ending_value: 508.6996454576198, return_percent: 1.73993, difference: -4.67539 };
  assert.deepEqual(formatStrategy(row, crossings), {
    ending: "$508.70", ownReturn: "+1.7%", tone: "positive", gap: "−$24.95", relative: "−4.7%",
  });
});

test("a loss can beat crossings and the gap uses unrounded ending values", () => {
  const row = { invested: 1500, ending_value: 1200.006, return_percent: -19.9996, difference: 20.00012 };
  assert.deepEqual(formatStrategy(row, { invested: 1500, ending_value: 1000.004 }), {
    ending: "$1,200.01", ownReturn: "−20.0%", tone: "negative", gap: "+$200.00", relative: "+20.0%",
  });
});

test("ties including tiny differences have no plus or minus sign", () => {
  for (const epsilon of [0, -0.001, 0.001]) {
    const row = { invested: 500, ending_value: 500 + epsilon, return_percent: epsilon / 5, difference: epsilon / 5 };
    assert.deepEqual(formatStrategy(row, { invested: 500, ending_value: 500 }), {
      ending: "$500.00", ownReturn: "0.0%", tone: "", gap: "$0.00", relative: "0.0%",
    });
  }
});

test("a period without buys has no return or gap", () => {
  const row = { invested: 0, ending_value: 0, return_percent: null, difference: null };
  assert.deepEqual(formatStrategy(row, row), {
    ending: "$0.00", ownReturn: "—", tone: "", gap: "—", relative: "—",
  });
});
