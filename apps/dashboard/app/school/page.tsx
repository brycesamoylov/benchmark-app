import { Suspense } from "react";

import { SchoolScreen } from "@/components/screens/school-screen";
import { LoadingState } from "@/components/ui";

export default function SchoolPage() {
  return <Suspense fallback={<LoadingState />}><SchoolScreen /></Suspense>;
}
