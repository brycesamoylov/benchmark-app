import { Suspense } from "react";

import { CompareScreen } from "@/components/screens/compare-screen";
import { LoadingState } from "@/components/ui";

export default function ComparePage() {
  return <Suspense fallback={<LoadingState />}><CompareScreen /></Suspense>;
}
