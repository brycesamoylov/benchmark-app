"use client";
import { useEffect } from "react";
export default function MicipGoalsPage() {
  useEffect(() => { window.location.replace("/authorizer-goals/"); }, []);
  return <p>This page has moved. <a href="/authorizer-goals/">Open Authorizer Goals</a></p>;
}
