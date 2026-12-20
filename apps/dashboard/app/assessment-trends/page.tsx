import { Suspense } from "react";
import { AssessmentTrendsScreen } from "@/components/screens/assessment-trends-screen";
import { LoadingState } from "@/components/ui";

export default function AssessmentTrendsPage() {
  return <Suspense fallback={<LoadingState label="Loading Assessment Trends" />}><AssessmentTrendsScreen /></Suspense>;
}
