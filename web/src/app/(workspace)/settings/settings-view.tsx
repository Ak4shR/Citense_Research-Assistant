"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { apiDelete, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { usageThisHour } from "@/lib/data";
import { useAsync } from "@/lib/hooks";
import { supabase } from "@/lib/supabase";
import { Button, Dialog, ErrorNote, Field, Skeleton, inputClass, useToast } from "@/components/ui";

const LABELS: Record<string, string> = { ask: "Questions", job: "Reports, comparisons and reviews", ingest: "Papers added" };

export function SettingsView() {
  const { user, isGuest, signOut } = useAuth();
  const router = useRouter();
  const me = useAsync("me", () => apiGet<{ quotas: Record<string, number>; ai: boolean }>("/v1/me"));
  const usage = useAsync("usage", usageThisHour);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const [deleting, setDeleting] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  return (
    <div className="account-desk mx-auto max-w-2xl px-6 py-10 lg:px-10">
      <h1 className="text-2xl font-semibold tracking-tight">Account and usage</h1>

      <section className="mt-8">
        <h2 className="text-base font-semibold">Account</h2>
        {isGuest ? (
          <div className="mt-2">
            <p className="text-ink-2">
              You&apos;re using a guest session. It lasts in this browser until you sign out. Add your email to keep your projects and sign in anywhere.
            </p>
            <form
              className="mt-4 flex flex-wrap items-end gap-2"
              onSubmit={async (e) => {
                e.preventDefault();
                setBusy(true);
                setError(null);
                const { error } = await supabase().auth.updateUser(
                  { email: email.trim() },
                  { emailRedirectTo: `${window.location.origin}/auth/callback?next=/settings` },
                );
                setBusy(false);
                if (error) setError(error.message);
                else toast("Check your inbox to confirm your email");
              }}
            >
              <div className="min-w-64 flex-1">
                <Field label="Email">
                  <input type="email" required className={inputClass} value={email} onChange={(e) => setEmail(e.target.value)} />
                </Field>
              </div>
              <Button type="submit" busy={busy}>
                Keep my work
              </Button>
            </form>
            <div className="mt-3">
              <ErrorNote error={error} />
            </div>
          </div>
        ) : (
          <p className="mt-2 text-ink-2">
            Signed in as <span className="font-medium text-ink">{user?.email}</span>.
          </p>
        )}
      </section>

      <section className="mt-10">
        <h2 className="text-base font-semibold">This hour</h2>
        <p className="mt-1 text-sm text-ink-3">Citense is free to use. Hourly limits keep it fast for everyone and reset on a rolling basis.</p>
        {me.loading || usage.loading ? (
          <Skeleton className="mt-4 h-24" />
        ) : me.error ? (
          <div className="mt-4">
            <ErrorNote error={me.error} onRetry={me.reload} />
          </div>
        ) : (
          <ul className="mt-4 space-y-4">
            {Object.entries(me.data?.quotas ?? {}).map(([kind, limit]) => {
              const used = Math.min(usage.data?.[kind] ?? 0, limit);
              return (
                <li key={kind}>
                  <div className="flex justify-between text-sm">
                    <span>{LABELS[kind] ?? kind}</span>
                    <span className="tabular-nums text-ink-2">
                      {used} of {limit}
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 rounded-full bg-rule" role="meter" aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used} aria-label={LABELS[kind]}>
                    <div className="h-2 rounded-full bg-pen" style={{ width: `${(used / limit) * 100}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {me.data && !me.data.ai && (
          <p className="mt-4 text-sm text-warn">The AI model isn&apos;t connected on this server, so answers quote the papers directly instead of being written.</p>
        )}
      </section>

      <section className="mt-10 border-t border-rule pt-6">
        <Button
          variant="secondary"
          onClick={async () => {
            await signOut();
            router.replace("/");
          }}
        >
          Sign out
        </Button>
        {isGuest && (
          <p className="mt-2 text-sm text-ink-3">
            After you sign out of a guest session you can&apos;t get back into it. Its projects are deleted automatically
            after 30 days, or delete them now below.
          </p>
        )}
      </section>

      <section className="mt-10 border-t border-rule pt-6">
        <h2 className="text-base font-semibold">Delete your account</h2>
        <p className="mt-1 text-sm text-ink-2">
          Permanently deletes your account and everything in it: projects, uploaded PDFs, conversations, reports and
          reviews. This can&apos;t be undone.
        </p>
        <Button variant="danger" className="mt-4" onClick={() => setDeleting(true)}>
          Delete account
        </Button>
      </section>

      <Dialog
        open={deleting}
        onClose={() => {
          setDeleting(false);
          setConfirmText("");
          setDeleteError(null);
        }}
        title="Delete your account?"
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setDeleteBusy(true);
            setDeleteError(null);
            try {
              await apiDelete("/v1/me");
              await signOut();
              window.location.replace("/");
            } catch (err) {
              setDeleteError(err instanceof Error ? err.message : "Your account couldn't be deleted. Please try again.");
              setDeleteBusy(false);
            }
          }}
        >
          <p className="text-ink-2">
            Everything in your account will be deleted straight away, including your uploaded PDFs. Type{" "}
            <span className="font-semibold text-ink">delete</span> to confirm.
          </p>
          <div className="mt-4">
            <Field label="Confirmation">
              <input className={inputClass} value={confirmText} onChange={(e) => setConfirmText(e.target.value)} autoComplete="off" />
            </Field>
          </div>
          <div className="mt-3">
            <ErrorNote error={deleteError} />
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setDeleting(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" busy={deleteBusy} disabled={confirmText.trim().toLowerCase() !== "delete"}>
              Delete everything
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
