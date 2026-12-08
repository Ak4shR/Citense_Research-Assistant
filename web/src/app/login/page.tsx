import type { Metadata } from "next";
import { Suspense } from "react";
import { FullPageSpinner } from "@/components/shell";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };

export const instant = false;

export default function LoginPage() {
  return (
    <Suspense fallback={<FullPageSpinner />}>
      <LoginForm />
    </Suspense>
  );
}
