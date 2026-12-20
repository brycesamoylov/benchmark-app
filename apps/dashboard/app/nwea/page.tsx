import { Suspense } from "react";

import { NWEAScreen } from "@/components/screens/nwea-screen";
import { LoadingState } from "@/components/ui";

export default function NWEAPage() {
  return (
    <Suspense fallback={<LoadingState label="Loading NWEA Growth" />}>
      <NWEAScreen />
    </Suspense>
  );
}
