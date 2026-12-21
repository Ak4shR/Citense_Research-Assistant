import { useState, type ReactNode } from "react";
import { ArrowUpRight, LibraryBig, Network, NotebookPen } from "lucide-react";
import { apiGet } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { listReviews } from "@/lib/data";
import { PartialEvidence } from "@/components/partial-evidence";
import { useAgentJob } from "@/lib/job";
import { method, type Activity } from "@/lib/library";
import type { Citation, Paper, ReviewSection, LiteratureReview, Project } from "@/lib/types";
import { Button, Dialog, ErrorNote, inputClass, Skeleton, useToast } from "./ui";
import { CitationMap } from "./citation-map";
import { CitedText } from "./cited-text";

export function Overview({
  project,
  papers,
  ask,
  open,
  children,
}: {
  project: Project;
  papers: Paper[];
  ask: (q: string, submit?: boolean) => void;
  open: (c: Citation) => void;
  children: (p: Paper[], reported?: ReadonlySet<string>) => ReactNode;
}) {
  const ready = papers.filter((p) => p.status === "ready");
  const key = project.id + ready.map((p) => p.id).join();
  const stats = useAsync(ready.length ? key : null, () => apiGet<Activity>("/v1/projects/" + project.id + "/overview"));
  const past = useAsync(ready.length > 1 ? key : null, () => listReviews(project.id));
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState("All papers");
  const [dialog, setDialog] = useState("");
  const [current, setCurrent] = useState<LiteratureReview>();
  const [queue, setQueue] = useState<string[]>([]);
  const job = useAgentJob<{ review: LiteratureReview }>();
  const toast = useToast();
  const reports = stats.data?.reports ?? {};
  const reported = stats.data ? new Set(Object.keys(reports)) : undefined;
  const done = ready.filter((p) => reports[p.id]);
  const missing = ready.filter((p) => !reports[p.id]);
  const questions = stats.data?.questions ?? [];
  const multi = ready.length > 1;
  const saved = past.data?.find(
    (r) => r.data.notes && r.data.scope?.length === ready.length && ready.every((p) => r.data.scope?.includes(p.id)),
  )?.data;
  const notes = stats.data?.notes ?? current ?? saved;
  const sections: ReviewSection[] = multi
    ? (notes?.sections ?? [])
    : (reports[ready[0]?.id]?.filter((s) => s.title !== "Method & architecture") ?? []);
  const methods = new Map(
    ready.map((p) => [p.id, method(reports[p.id]?.find((s) => s.title === "Method & architecture"))]),
  );
  const groups = new Map<string, Paper[]>();
  for (const p of mode === "With reports" ? done : mode === "Missing reports" ? missing : papers) {
    const group =
      mode === "Timeline"
        ? String(p.year ?? "Unknown year")
        : mode === "Methods"
          ? (methods.get(p.id)?.name ?? "Unclassified")
          : "";
    groups.set(group, [...(groups.get(group) ?? []), p]);
  }
  async function generate() {
    if (dialog === "Research notes") {
      const result = await job.run("/v1/review", {
        project_id: project.id,
        notes: true,
        sections: 2,
        topic: project.name,
      });
      if (!result) return;
      setCurrent(result.review);
    } else {
      for (const id of queue) {
        if (!(await job.run("/v1/papers/" + id + "/report", { refresh: false }))) return;
        setQueue((q) => q.filter((k) => k !== id));
        await stats.reload();
      }
    }
    setDialog("");
    toast("Finished checking the evidence");
  }
  if (!ready.length) return children(papers);
  return (
    <div className="space-y-5">
      {stats.loading && !stats.data ? (
        <Skeleton className="h-10" />
      ) : (
        stats.data && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-ink-2">
            <button className="text-pen underline" onClick={() => setMode("With reports")}>
              {done.length} {done.length === 1 ? "report" : "reports"}
            </button>{" "}
            for{" "}
            <button className="text-pen underline" onClick={() => setMode("All papers")}>
              {ready.length} ready {ready.length === 1 ? "paper" : "papers"}
            </button>
            {!!missing.length && (
              <>
                <button className="underline" onClick={() => setMode("Missing reports")}>
                  {missing.length} missing
                </button>
                <button
                  className="font-semibold text-pen"
                  onClick={() => {
                    setQueue(missing.slice(0, 3).map((p) => p.id));
                    setDialog("Generate reports");
                  }}
                >
                  Generate the rest →
                </button>
              </>
            )}
            <button className="sm:ml-auto text-pen underline" onClick={() => setDialog("Reading activity")}>
              {questions.length} answered {questions.length === 1 ? "question" : "questions"}
            </button>
          </div>
        )
      )}
      <ErrorNote error={stats.error} onRetry={stats.reload} />
      <div className="grid gap-6 source-grid">
        <div className="min-w-0 space-y-5">

          <div className="flex flex-wrap items-center gap-3">
            <h2 className="mr-auto flex items-center gap-2 text-lg font-semibold">
              <LibraryBig size={19} /> Papers
            </h2>
            <select
              className="rounded-lg border border-rule bg-sheet p-2"
              aria-label="Paper view"
              value={mode}
              onChange={(e) => setMode(e.target.value)}
            >
              {["All papers", "With reports", "Missing reports", "Methods", "Timeline", "Citation map"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
            <button className="flex items-center gap-1 text-sm text-pen" onClick={() => setMode("Citation map")}>
              <Network size={16} /> Citation map
            </button>
          </div>
          {mode === "Citation map" ? (
            <CitationMap key={key} papers={ready} open={open} />
          ) : (
            <>
              {mode === "Methods" && (
                <p className="text-sm text-ink-2">
                  Grouped by method terms in checked report passages. Open a group heading to inspect the first match.
                </p>
              )}
              {!groups.size && <p>No papers match this view.</p>}
              {[...groups]
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([name, items]) => {
                  const ref = methods.get(items[0].id)?.citation;
                  return (
                    <section key={name}>
                      {name && (
                        <h3 className="mb-2 font-semibold">
                          {mode === "Methods" && ref ? (
                            <button className="text-pen underline" onClick={() => open(ref)}>
                              {name}
                            </button>
                          ) : (
                            name
                          )}
                        </h3>
                      )}
                      {children(items, reported)}
                    </section>
                  );
                })}
            </>
          )}
        </div>
        <div className="min-w-0 space-y-5 source-tools">
          <form
            className="folio project-ask space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (draft.trim()) ask(draft.trim(), true);
            }}
          >
            <label className="font-semibold" htmlFor="across">
              Ask across this project
            </label>
            <div className="mt-3 flex gap-2">
              <input
                className={inputClass+" min-w-0 flex-1"}
                id="across"
                value={draft}
                maxLength={2000}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Ask about your papers"
              />
              <Button type="submit" className="shrink-0 whitespace-nowrap">
                Ask <ArrowUpRight size={16} />
              </Button>
            </div>
            <div className="flex flex-wrap gap-2">
              {[
                "What does “" + ready[0].title + "” contribute?",
                multi ? "Where do these papers disagree?" : "What limitations do the authors discuss?",
              ].map((q) => (
                <button
                  type="button"
                  key={q}
                  className="max-w-full truncate rounded-full bg-pen-wash px-3 py-1 text-sm text-pen"
                  onClick={() => ask(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </form>
        <aside className="folio h-fit space-y-4">
          <h2 className="flex items-center gap-2 font-serif text-2xl">
            <NotebookPen size={20} className="text-pen" /> Research notes
          </h2>
          <ErrorNote error={past.error} onRetry={past.reload} />
          {sections.map((s) => {
            const refs = s.citations?.filter((c) => ready.some((p) => p.id === c.doc_id)) ?? [];
            const valid =
              s.status === "verified" &&
              refs.length &&
              refs.length === s.citations.length &&
              (s.title !== "Shared themes" || new Set(refs.map((c) => c.doc_id)).size >= 2);
            return (
              <section className="border-t border-rule pt-3" key={s.title}>
                <h3 className="mb-2 font-semibold">{s.title}</h3>
                {valid ? (
                  <CitedText
                    text={s.text}
                    markers={refs.map((c) => c.marker)}
                    onCite={(n) => {
                      const c = refs.find((r) => r.marker === n);
                      if (c) open(c);
                    }}
                  />
                ) : (
                  <p>Insufficient evidence for this section.</p>
                )}
              </section>
            );
          })}
          {!sections.length && (
            <p className="text-ink-2">
              {multi
                ? "Find shared themes and open problems, with links to the supporting passages."
                : "A checked summary and limitations will appear here when available in the paper report."}
            </p>
          )}
          {multi && !stats.data?.notes && (
            <>
              <p className="text-sm text-ink-3">
                Estimated 12 model calls for this project, including retrieval and checks. One review job.
              </p>
              <Button variant="secondary" onClick={() => setDialog("Research notes")}>
                {notes ? "Refresh" : "Generate"} research notes
              </Button>
            </>
          )}
        </aside>
        </div>
      </div>
      <Dialog
        open={!!dialog}
        title={dialog}
        onClose={() => {
          if (!job.running) setDialog("");
        }}
      >
        {dialog === "Reading activity" ? (
          <div className="space-y-3">
            <p>
              Reports available for {done.length} · Questions with citations {questions.length}. Page opens are not
              tracked.
            </p>
            {questions.map((q, i) => (
              <button key={i} className="block text-left text-pen underline" onClick={() => ask(q.question)}>
                {q.question}
              </button>
            ))}
            <p>Choose a question to edit and ask again.</p>
          </div>
        ) : (
          <div className="space-y-4">
            {dialog === "Research notes" ? (
              <p>
                Check shared themes and open problems across {ready.length} ready {ready.length === 1 ? "paper" : "papers"}. Estimate 12 model calls including search and verification.
              </p>
            ) : (
              <>
                {missing.map((p) => (
                  <label key={p.id} className="block">
                    <input
                      type="checkbox"
                      disabled={job.running}
                      checked={queue.includes(p.id)}
                      onChange={() =>
                        setQueue((ids) => (ids.includes(p.id) ? ids.filter((k) => k !== p.id) : [...ids, p.id]))
                      }
                    />{" "}
                    {p.title}
                  </label>
                ))}
                <p>
                  {queue.length} jobs, one at a time. Estimated {28 * queue.length} calls including retrieval. Stops at the first error or quota limit.
                </p>
              </>
            )}
            <PartialEvidence parts={job.parts} open={open} />
            <ErrorNote error={job.error} />
            {job.running && <p role="status">{job.message}</p>}
            <Button onClick={generate} disabled={dialog === "Generate reports" && !queue.length} busy={job.running}>
              Start generation
            </Button>
            {job.running && (
              <Button variant="secondary" onClick={job.cancel}>
                Stop
              </Button>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
