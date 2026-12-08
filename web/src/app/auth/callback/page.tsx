import { Suspense } from "react";
import { FullPageSpinner } from "@/components/shell";
import { Callback } from "./callback";

export const instant = false;

export default function AuthCallbackPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <Callback />
    </Suspense>
  );
}
