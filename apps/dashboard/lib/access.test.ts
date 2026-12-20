import { describe, expect, it } from "vitest";
import { canManage, visibleNavigation, type AccessIdentity } from "./access";

const viewer: AccessIdentity = { mode: "iap", role: "viewer", subject: "fictional-viewer", email: "viewer@example.invalid" };
const items = [{ href: "/" }, { href: "/setup/" }, { href: "/goal-admin/" }, { href: "/authorizer-goals/" }];

describe("staff permissions", () => {
  it("hides management links until administrator access is verified", () => {
    expect(canManage(null)).toBe(false);
    expect(visibleNavigation(items, null)).toEqual([items[0], items[3]]);
    expect(visibleNavigation(items, viewer)).toEqual([items[0], items[3]]);
  });
  it("preserves all navigation for an administrator", () => {
    const admin: AccessIdentity = { ...viewer, role: "administrator" };
    expect(canManage(admin)).toBe(true);
    expect(visibleNavigation(items, admin)).toEqual(items);
  });
});
