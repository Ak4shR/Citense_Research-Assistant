"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { supabase, supabaseConfigured } from "@/lib/supabase";
import { Button } from "../ui";

/** Starts a guest session and opens the workspace (falls back to the sign-in page). */
export function TryButton({ children, variant = "primary" }: { children: React.ReactNode; variant?: "primary" | "secondary" }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <Button
      variant={variant}
      busy={busy}
      onClick={async () => {
        if (!supabaseConfigured()) return router.push("/login");
        setBusy(true);
        const sb = supabase();
        const { data } = await sb.auth.getSession();
        if (!data.session) {
          const { error } = await sb.auth.signInAnonymously();
          if (error) {
            setBusy(false);
            return router.push("/login");
          }
        }
        router.push("/library");
      }}
    >
      {children}
    </Button>
  );
}
