import test from "node:test";
import assert from "node:assert/strict";
import { alertStatus } from "../lib/alert-status.js";

test("saved preferences are distinct from delivery readiness", () => {
  const line = {push_enabled:true, alert_buy:true};
  const state = {storage:"local", settings:{phone_buy:true}, push:{enabled:true,last_synced:"yesterday"}};
  const phone = {installed:true,supported:true,permission:"granted",server:true};
  assert.equal(alertStatus(line,state,phone), "Alerts ready");
  assert.match(alertStatus(line,state,{...phone,installed:false}), /Home Screen/);
  assert.match(alertStatus(line,state,{...phone,permission:"denied"}), /phone settings/);
  assert.match(alertStatus(line,state,{...phone,server:false}), /server setup/);
  assert.match(alertStatus(line,{...state,push:{...state.push,pending:true}},phone), /pending/);
  assert.match(alertStatus(line,{...state,settings:{phone_buy:false}},phone), /Settings/);
  assert.match(alertStatus({...line,alert_buy:false},state,phone), /Choose/);
  assert.match(alertStatus({...line,push_enabled:false},state,phone), /off/);
  assert.match(alertStatus(line,{...state,storage:"worker"},phone), /unavailable/);
  assert.equal(line.alert_buy, true);
});
