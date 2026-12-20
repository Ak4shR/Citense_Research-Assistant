"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "../ui";

/** Starts a guest session and opens the workspace; if guest sessions are unavailable, says so and offers email sign-in. */
export function TryButton({
  children,
  destination = "demo",
  variant = "primary",
}: {
  children: React.ReactNode;
  destination?: "demo" | "library";
  variant?: "primary" | "secondary";
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<"auth" | "demo" | null>(null);
  return (
    <span className="relative inline-flex">
      <Button
        variant={variant}
        busy={busy}
        onClick={async () => {
          setBusy(true);
          setFailed(null);
          let stage: "auth" | "demo" = "auth";
          try {
            const { supabase, supabaseConfigured } = await import("@/lib/supabase");
            if (!supabaseConfigured()) return router.push("/login");
            const sb = supabase();
            const { data, error } = await sb.auth.getSession();
            if (error) throw error;
            if (!data.session) {
              const guest = await sb.auth.signInAnonymously();
              if (guest.error) throw guest.error;
            }
            if (destination === "library") return router.push("/library");
            stage = "demo";
            const { listProjects } = await import("@/lib/data");
            const project = (await listProjects()).find(
              (p) => p.is_public && p.name === "Retrieval-augmented generation (demo)",
            );
            if (!project) throw new Error("Demo unavailable");
            router.push(`/projects/${project.id}`);
          } catch {
            setBusy(false);
            setFailed(stage);
          }
        }}
      >
        {children}
      </Button>
      {failed && (
        <span
          role="alert"
          className="absolute left-0 top-full z-10 mt-2 w-72 rounded border border-rule bg-sheet p-3 text-left text-sm text-ink-2 shadow-sm"
        >
          {failed === "demo" ? (
            <>
              The demo is unavailable. Try again or{" "}
              <Link href="/library" className="underline">
                open your projects
              </Link>
              .
            </>
          ) : (
            <>
              Guest sessions are busy right now. Try again in a minute, or{" "}
              <Link href="/login" className="font-medium text-pen underline underline-offset-2">
                sign in with your email
              </Link>
              .
            </>
          )}
        </span>
      )}
    </span>
  );
}
