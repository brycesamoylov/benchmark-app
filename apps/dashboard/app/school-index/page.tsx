import { Suspense } from "react";
import { SchoolIndexScreen } from "@/components/screens/school-index-screen";
import { LoadingState } from "@/components/ui";

export default function SchoolIndexPage() {
  return <Suspense fallback={<LoadingState label="Loading School Index" />}><SchoolIndexScreen /></Suspense>;
}
