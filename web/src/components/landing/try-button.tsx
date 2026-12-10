"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { supabase, supabaseConfigured } from "@/lib/supabase";
import { Button } from "../ui";

/** Starts a guest session and opens the workspace; if guest sessions are unavailable, says so and offers email sign-in. */
export function TryButton({ children, variant = "primary" }: { children: React.ReactNode; variant?: "primary" | "secondary" }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <span className="relative inline-flex">
      <Button
        variant={variant}
        busy={busy}
        onClick={async () => {
          if (!supabaseConfigured()) return router.push("/login");
          setBusy(true);
          setFailed(false);
          const sb = supabase();
          const { data } = await sb.auth.getSession();
          if (!data.session) {
            const { error } = await sb.auth.signInAnonymously();
            if (error) {
              setBusy(false);
              setFailed(true);
              return;
            }
          }
          router.push("/library");
        }}
      >
        {children}
      </Button>
      {failed && (
        <span role="alert" className="absolute left-0 top-full z-10 mt-2 w-72 rounded border border-rule bg-sheet p-3 text-left text-sm text-ink-2 shadow-sm">
          Guest sessions are busy right now. Try again in a minute, or{" "}
          <Link href="/login" className="font-medium text-pen underline underline-offset-2">
            sign in with your email
          </Link>
          .
        </span>
      )}
    </span>
  );
}
