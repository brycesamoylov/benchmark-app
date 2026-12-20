import { Suspense } from "react";

import { PerformanceScreen } from "@/components/screens/performance-screen";
import { LoadingState } from "@/components/ui";

export default function PerformancePage() {
  return <Suspense fallback={<LoadingState />}><PerformanceScreen /></Suspense>;
}
