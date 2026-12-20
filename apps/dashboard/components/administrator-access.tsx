"use client";

import { useApi } from "@/lib/api";
import { canManage, type AccessIdentity } from "@/lib/access";
import { ErrorState, LoadingState } from "@/components/ui";

export function AdministratorAccess({ children }: { children: React.ReactNode }) {
  const access = useApi<AccessIdentity>("/api/access/me");
  if (access.loading) return <LoadingState />;
  if (access.error) return <ErrorState message={access.error} />;
  if (!canManage(access.data)) return <section className="panel">
    <h1>Administrator access required</h1>
    <p>You can view results and download reports. Your administrator manages imports and goal changes.</p>
    <a href="/">Open portfolio overview</a>
  </section>;
  return <>{children}</>;
}
