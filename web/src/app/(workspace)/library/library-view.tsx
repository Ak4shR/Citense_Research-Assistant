"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FlaskConical, FolderClosed, Plus } from "lucide-react";
import { supabase } from "@/lib/supabase";
import { useAsync } from "@/lib/hooks";
import { useProjects } from "@/lib/projects";
import type { Project } from "@/lib/types";
import { NewProjectDialog } from "@/components/shell";
import { Button, ErrorNote, Skeleton, timeAgo } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export function LibraryView() {
  const { mine, demo, loading, error, reload, preparingDemo } = useProjects();
  const { isGuest } = useAuth();
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const counts = useAsync(loading ? null : `counts:${mine.length + demo.length}`, async () => {
    const { data } = await supabase().from("papers").select("project_id,status").limit(5000);
    const out: Record<string, number> = {};
    for (const r of (data ?? []) as { project_id: string }[]) out[r.project_id] = (out[r.project_id] ?? 0) + 1;
    return out;
  });

  return (
    <div className="library-index mx-auto max-w-5xl px-6 py-10 lg:px-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
          <p className="mt-1 text-ink-2">Open a project to read, question and compare its papers.</p>
        </div>
        <Button onClick={() => setCreating(true)}>
          <Plus className="size-4" /> New project
        </Button>
      </div>

      {isGuest && (
        <p className="mt-6 rounded-[var(--radius-control)] border border-rule bg-sheet px-4 py-3 text-sm text-ink-2">
          You&apos;re using a guest session. <Link href="/settings" className="font-medium text-pen underline underline-offset-2">Add your email</Link> to keep your
          projects when you sign in on another device.
        </p>
      )}

      <div className="mt-8">
        <ErrorNote error={error} onRetry={reload} />
        {loading ? (
          <div className="space-y-3">
            <Skeleton className="h-16" />
            <Skeleton className="h-16" />
          </div>
        ) : (
          <>
            <ProjectList title="Your projects" projects={mine} counts={counts.data} icon={<FolderClosed className="size-5" />} />
            <div className="mt-10">
              <ProjectList
                title="Demo library"
                projects={demo}
                counts={counts.data}
                icon={<FlaskConical className="size-5" />}
                empty={preparingDemo ? "Preparing the demo papers. This takes about a minute the first time." : "No demo library on this server."}
                note="Shared with everyone and read-only. Open a paper's report or ask a question to see how Citense works."
              />
            </div>
          </>
        )}
      </div>
      <NewProjectDialog open={creating} onClose={() => setCreating(false)} onCreated={async (id) => (await reload(), router.push(`/projects/${id}`))} />
    </div>
  );
}

function ProjectList({
  title,
  projects,
  counts,
  icon,
  empty,
  note,
}: {
  title: string;
  projects: Project[];
  counts?: Record<string, number>;
  icon: React.ReactNode;
  empty?: string;
  note?: string;
}) {
  return (
    <section>
      <h2 className="text-base font-semibold">{title}</h2>
      {note && <p className="mt-0.5 text-sm text-ink-3">{note}</p>}
      {!projects.length ? (
        <p className="mt-3 text-sm text-ink-3">{empty ?? "None yet."}</p>
      ) : (
        <ul className="project-shelf mt-3">
          {projects.map((p) => (
            <li key={p.id}>
              <Link onNavigate={() => window.scrollTo({ top: 0, behavior: "instant" })} data-public={p.is_public} href={`/projects/${p.id}`} className="flex items-center gap-4 px-4 py-3.5 hover:bg-paper">
                <span className="text-ink-3">{icon}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{p.name}</span>
                  {p.description && <span className="block truncate text-sm text-ink-3">{p.description}</span>}
                </span>
                <span className="shrink-0 text-right text-sm text-ink-3">
                  <span className="block text-ink-2">{counts ? `${counts[p.id] ?? 0} papers` : " "}</span>
                  <span className="block">{timeAgo(p.updated_at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
