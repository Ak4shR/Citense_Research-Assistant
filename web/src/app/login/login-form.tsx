"use client";

import { Appearance } from "@/components/appearance";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { safeNextPath } from "@/lib/safe";
import { useEffect, useState } from "react";
import { MailCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { supabase } from "@/lib/supabase";
import { Button, ErrorNote, Field, Logo, inputClass } from "@/components/ui";

function nextPath(): string {
  return safeNextPath(new URLSearchParams(window.location.search).get("next"));
}

export function LoginForm() {
  // The form can render statically. Keep submission disabled until the browser resolves the session.
  const router = useRouter();
  const { ready, session } = useAuth();
  const canSignIn = ready && !session;
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState<"email" | "guest" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (ready && session) router.replace(nextPath());
  }, [ready, session, router]);

  async function sendLink(e: React.FormEvent) {
    e.preventDefault();
    if (!canSignIn || busy) return;
    setBusy("email");
    setError(null);
    const redirect = `${window.location.origin}/auth/callback?next=${encodeURIComponent(nextPath())}`;
    const { error } = await supabase().auth.signInWithOtp({ email: email.trim(), options: { emailRedirectTo: redirect } });
    setBusy(null);
    if (error) setError(error.message.includes("rate") ? "Too many sign-in emails were sent. Wait a minute and try again." : error.message);
    else setSent(true);
  }

  async function guest() {
    if (!canSignIn || busy) return;
    setBusy("guest");
    setError(null);
    const { error } = await supabase().auth.signInAnonymously();
    setBusy(null);
    if (error) {
      setError(
        /anonymous/i.test(error.message)
          ? "Guest access isn't switched on for this site yet. Sign in with your email instead."
          : error.message,
      );
    }
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="px-6 py-5">
        <div className="flex items-center gap-3"><Logo /><Appearance /></div>
      </header>
      <main className="flex flex-1 items-start justify-center px-6 pt-[8vh]">
        <div className="w-full max-w-sm">
          {sent ? (
            <div>
              <MailCheck className="size-8 text-pen" aria-hidden />
              <h1 className="mt-4 text-2xl font-semibold tracking-tight">Check your inbox</h1>
              <p className="mt-2 text-ink-2">
                We sent a sign-in link to <span className="font-medium text-ink">{email}</span>. Open it on this device to continue.
              </p>
              <button onClick={() => setSent(false)} className="mt-6 text-sm font-medium text-pen underline underline-offset-2">
                Use a different email
              </button>
            </div>
          ) : (
            <>
              <h1 className="text-2xl font-semibold tracking-tight">Sign in to Citense</h1>
              <p className="mt-2 text-ink-2">Your projects, papers and conversations are private to your account.</p>
              <form onSubmit={sendLink} className="mt-8 space-y-4">
                <Field label="Email">
                  <input
                    type="email"
                    disabled={!canSignIn}
                    required
                    autoComplete="email"
                    className={inputClass}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@university.ac.uk"
                  />
                </Field>
                <Button type="submit" className="w-full" busy={busy === "email"} disabled={!canSignIn || !!busy}>
                  Email me a sign-in link
                </Button>
              </form>
              <div className="my-6 flex items-center gap-3 text-sm text-ink-3">
                <span className="h-px flex-1 bg-rule" />
                or
                <span className="h-px flex-1 bg-rule" />
              </div>
              <Button variant="secondary" className="w-full" onClick={guest} busy={busy === "guest"} disabled={!canSignIn || !!busy}>
                Continue as a guest
              </Button>
              <p className="mt-3 text-sm text-ink-3">
                Guests can try everything. Add an email later in Account to keep your work.
              </p>
              <p className="mt-6 text-sm text-ink-3">
                Your data stays private to you.{" "}
                <Link href="/privacy" className="font-medium text-pen hover:underline">
                  How Citense handles it
                </Link>
              </p>
              <div className="mt-6">
                <ErrorNote error={error} />
              </div>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
