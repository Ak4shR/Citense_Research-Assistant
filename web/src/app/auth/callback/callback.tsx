"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useState } from "react";
import { browser } from "react-dom";
import { supabase } from "@/lib/supabase";
import { FullPageSpinner } from "@/components/shell";

/** Finishes an email sign-in: exchanges the code from the link for a session, then continues. */
export function Callback() {
  use(browser("The sign-in code is exchanged in the browser."));
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const next = params.get("next") ?? "/library";
    const safeNext = next.startsWith("/") && !next.startsWith("//") ? next : "/library";
    const code = params.get("code");
    const failure = params.get("error_description");
    (async () => {
      if (failure) return setError(failure);
      const sb = supabase();
      if (code) {
        const { error } = await sb.auth.exchangeCodeForSession(code);
        if (error && !(await sb.auth.getSession()).data.session) return setError(error.message);
      }
      router.replace(safeNext);
    })();
  }, [router]);

  if (!error) return <FullPageSpinner />;
  return (
    <div className="mx-auto max-w-sm px-6 pt-[15vh]">
      <h1 className="text-xl font-semibold">That sign-in link didn&apos;t work</h1>
      <p className="mt-2 text-ink-2">{error}. Links expire after an hour and work once.</p>
      <Link href="/login" className="mt-6 inline-block font-medium text-pen underline underline-offset-2">
        Send a new link
      </Link>
    </div>
  );
}
