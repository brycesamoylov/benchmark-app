export type AccessIdentity = {
  mode: "local" | "iap";
  role: "administrator" | "viewer";
  subject: string | null;
  email: string | null;
};

export function canManage(identity: AccessIdentity | null): boolean {
  return identity?.role === "administrator";
}

export function visibleNavigation<T extends { href: string }>(items: T[], identity: AccessIdentity | null): T[] {
  return items.filter(item => canManage(identity) || !["/setup/", "/goal-admin/"].includes(item.href));
}
