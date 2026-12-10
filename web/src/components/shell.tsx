"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { use, useEffect, useState, type ReactNode } from "react";
import { browser } from "react-dom";
import { BookOpen, FlaskConical, FolderClosed, LogOut, Menu, Plus, Settings, X } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { createProject } from "@/lib/data";
import { ProjectsProvider, useProjects } from "@/lib/projects";
import { Button, Dialog, Field, Logo, Spinner, cx, inputClass, useToast } from "./ui";

export function Workspace({ children }: { children: ReactNode }) {
  use(browser("The workspace runs in the browser with the signed-in session."));
  const { ready, session } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (ready && !session) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [ready, session, router, pathname]);

  if (!ready || !session) return <FullPageSpinner />;
  return (
    <ProjectsProvider>
      <Frame>{children}</Frame>
    </ProjectsProvider>
  );
}

export function FullPageSpinner() {
  return (
    <div className="flex min-h-screen items-center justify-center text-ink-3">
      <Spinner className="size-6" />
    </div>
  );
}

function Frame({ children }: { children: ReactNode }) {
  // the mobile menu belongs to the page it was opened on, so navigating closes it
  const pathname = usePathname();
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const setOpen = (v: boolean) => setOpenOn(v ? pathname : null);
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[256px_1fr]">
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-rule bg-paper/95 px-4 backdrop-blur lg:hidden">
        <Logo href="/library" />
        <button aria-label="Open navigation" onClick={() => setOpen(true)} className="rounded p-2 text-ink-2 hover:bg-pen-wash">
          <Menu className="size-5" />
        </button>
      </header>
      <aside
        className={cx(
          "fixed inset-y-0 left-0 z-40 w-[256px] border-r border-rule bg-sheet transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <Sidebar onClose={() => setOpen(false)} />
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-ink/30 lg:hidden" onClick={() => setOpen(false)} />}
      <main className="min-w-0">{children}</main>
    </div>
  );
}

function NavLink({ href, icon, children, active }: { href: string; icon: ReactNode; children: ReactNode; active: boolean }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cx(
        "flex items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-1.5 text-[15px] transition-colors",
        active ? "bg-pen-wash font-medium text-ink" : "text-ink-2 hover:bg-paper hover:text-ink",
      )}
    >
      <span className={cx("shrink-0", active ? "text-pen" : "text-ink-3")}>{icon}</span>
      <span className="truncate">{children}</span>
    </Link>
  );
}

function Sidebar({ onClose }: { onClose: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isGuest, signOut } = useAuth();
  const { mine, demo, loading, preparingDemo, reload } = useProjects();
  const [creating, setCreating] = useState(false);

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center justify-between px-4">
        <Logo href="/library" />
        <button aria-label="Close navigation" onClick={onClose} className="rounded p-1.5 text-ink-3 hover:bg-pen-wash lg:hidden">
          <X className="size-4" />
        </button>
      </div>
      <nav className="flex-1 space-y-6 overflow-y-auto px-3 pb-4 pt-2">
        <div className="space-y-0.5">
          <NavLink href="/library" icon={<BookOpen className="size-4" />} active={pathname === "/library"}>
            All projects
          </NavLink>
        </div>
        <div>
          <div className="mb-1 flex items-center justify-between px-2.5">
            <span className="text-sm font-medium text-ink-3">Your projects</span>
            <button onClick={() => setCreating(true)} aria-label="New project" className="rounded p-1 text-ink-3 hover:bg-pen-wash hover:text-pen">
              <Plus className="size-4" />
            </button>
          </div>
          <div className="space-y-0.5">
            {loading && <div className="px-2.5 py-1.5 text-sm text-ink-3">Loading…</div>}
            {mine.map((p) => (
              <NavLink key={p.id} href={`/projects/${p.id}`} icon={<FolderClosed className="size-4" />} active={pathname === `/projects/${p.id}`}>
                {p.name}
              </NavLink>
            ))}
          </div>
        </div>
        <div>
          <div className="mb-1 px-2.5 text-sm font-medium text-ink-3">Demo library</div>
          <div className="space-y-0.5">
            {demo.map((p) => (
              <NavLink key={p.id} href={`/projects/${p.id}`} icon={<FlaskConical className="size-4" />} active={pathname === `/projects/${p.id}`}>
                {p.name.replace(/ \(demo\)$/, "")}
              </NavLink>
            ))}
            {!demo.length && !loading && (
              <div className="flex items-center gap-2 px-2.5 py-1.5 text-sm text-ink-3">
                {preparingDemo ? (
                  <>
                    <Spinner className="size-3.5" /> Preparing the demo papers…
                  </>
                ) : (
                  "Not available yet"
                )}
              </div>
            )}
          </div>
        </div>
      </nav>
      <div className="border-t border-rule p-3">
        <NavLink href="/settings" icon={<Settings className="size-4" />} active={pathname === "/settings"}>
          Account and usage
        </NavLink>
        <div className="mt-2 flex items-center justify-between gap-2 px-2.5">
          <span className="truncate text-sm text-ink-3" title={user?.email ?? ""}>
            {isGuest ? "Guest session" : user?.email}
          </span>
          <button
            onClick={async () => {
              await signOut();
              router.replace("/");
            }}
            aria-label="Sign out"
            title="Sign out"
            className="rounded p-1.5 text-ink-3 hover:bg-pen-wash hover:text-ink"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
      <NewProjectDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={async (id) => {
          await reload();
          router.push(`/projects/${id}`);
        }}
      />
    </div>
  );
}

export function NewProjectDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (id: string) => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <Dialog open={open} onClose={onClose} title="New project">
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!name.trim()) return;
          setBusy(true);
          try {
            const p = await createProject(name.trim(), description.trim());
            setName("");
            setDescription("");
            onClose();
            onCreated(p.id);
          } catch (err) {
            toast((err as Error).message, "bad");
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="Name">
          <input autoFocus className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} placeholder="e.g. Thesis: retrieval for medical QA" />
        </Field>
        <Field label="What is it about?" hint="Optional. A sentence helps you find it later.">
          <textarea className={cx(inputClass, "min-h-20")} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy} disabled={!name.trim()}>
            Create project
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
