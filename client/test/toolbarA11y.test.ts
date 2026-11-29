import assert from "node:assert/strict";
import test from "node:test";
import { ariaPressedOf, type ToolbarAction } from "../src/app/toolbarA11y.ts";

const icon = null as unknown as ToolbarAction["icon"];

const ordinary: ToolbarAction = {
  id: "fit",
  label: "Fit graph",
  icon,
  onSelect() {},
};

function toggle(pressed: boolean): ToolbarAction {
  return { id: "logs", label: "Logs", icon, pressed, onSelect() {} };
}

test("ordinary actions never expose aria-pressed", () => {
  assert.equal(ariaPressedOf(ordinary), undefined);
});

test("toggle actions expose pressed with a stable label", () => {
  assert.equal(toggle(true).label, "Logs");
  assert.equal(toggle(false).label, "Logs");
  assert.equal(ariaPressedOf(toggle(true)), true);
  assert.equal(ariaPressedOf(toggle(false)), false);
});
