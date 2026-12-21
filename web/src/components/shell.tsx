"use client";

import "./reading-room.css";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { use, useEffect, useState, type ReactNode } from "react";
import { browser } from "react-dom";
import { PanelLeft, Library, Folder, ChevronDown, CircleUserRound, Folders, LogOut, Plus, Search, Settings } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { createProject } from "@/lib/data";
import { ProjectsProvider, useProjects } from "@/lib/projects";
import { Appearance } from "./appearance";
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
    <ProjectsProvider key={session.user.id}>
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
  const pathname = usePathname();
  const router = useRouter();
  const { projects, reload, loading } = useProjects();
  const { user, isGuest, signOut } = useAuth();
  const [menu, setMenu] = useState<"switch" | "commands" | "profile" | "new" | null>(null);
  const [compact, setCompact] = useState(false);
  const [query, setQuery] = useState("");
  const close = () => { setMenu(null); setQuery(""); };
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!document.querySelector("dialog[open]")) setMenu("commands");
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const project = projects.find((p) => pathname === `/projects/${p.id}`);
  const matches = projects.filter((p) => p.name.toLowerCase().includes(query.trim().toLowerCase()));
  const item = "flex w-full items-center gap-3 rounded-lg p-3 text-left hover:bg-pen-wash";
  return (
    <div className="reading-room min-h-screen" data-compact={compact}>
      <nav className="reading-rail" aria-label="Research library">
        <div className="flex items-center justify-between">
          {!compact && <Logo href="/library" />}
          <button aria-label={compact ? "Expand navigation" : "Collapse navigation"}
            aria-expanded={!compact} onClick={() => setCompact(!compact)}>
            <PanelLeft size={18} />
          </button>
        </div>
        <Link href="/library" aria-label="Library" title="Library" aria-current={pathname === "/library" ? "page" : undefined}>
          <Library size={18} />{!compact && "Library"}
        </Link>
        {!compact && <div className="rail-list">
          <p>Projects</p>
          {projects.map(p => {
            const name = p.is_public ? p.name.replace(/ \(demo\)$/i, "") : p.name;
            return <Link key={p.id} href={`/projects/${p.id}`} prefetch={false}
              aria-current={project?.id === p.id ? "page" : undefined}
              aria-label={`Open project: ${name}`} title={p.name}>
              <Folder size={16} /><span className="truncate">{name}</span>
            </Link>;
          })}
        </div>}
        <Link className="mt-auto" href="/settings" prefetch={false} aria-label="Settings" title="Settings"
          aria-current={pathname === "/settings" ? "page" : undefined}>
          <Settings size={18} />{!compact && "Settings"}
        </Link>
      </nav>
      <header className="workbar sticky top-0 z-30 border-b border-rule bg-sheet/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-2 px-3 sm:gap-4 sm:px-8">
          <Logo href="/library" />
          <span className="h-5 border-l border-rule" />
          <button className="flex items-center gap-1 py-2 text-sm font-medium" onClick={() => setMenu("switch")}>
            <Folders className="hidden size-4 sm:block" /> Projects <ChevronDown className="size-4" />
          </button>
          <span className="hidden min-w-0 truncate text-sm text-ink-3 md:block">{project?.name}</span>
          <div className="flex-1" />
          <button onClick={() => setMenu("commands")} aria-label="Command menu · ⌘ / Ctrl K" aria-keyshortcuts="Meta+k Control+k"
            className="flex min-h-9 min-w-8 items-center justify-center gap-2 rounded-lg text-ink-2 hover:text-pen sm:border sm:border-rule sm:px-3">
            <Search className="size-4" /><kbd className="hidden text-xs sm:inline">⌘ / Ctrl K</kbd>
          </button>
          <Appearance />
          <button aria-label={isGuest ? "Guest profile menu" : "Profile menu"} onClick={() => setMenu("profile")} className="flex items-center gap-2 py-2 text-sm">
            <CircleUserRound className="size-6" /><span className="hidden sm:inline">{isGuest ? "Guest" : "Profile"}</span>
          </button>
        </div>
      </header>
      <Dialog open={menu === "profile"} onClose={close} title="Profile">
        <p className="break-all px-3 pb-2 text-sm text-ink-3">{isGuest ? "Guest session" : user?.email}</p>
        <Link className={item} href="/settings" onClick={close}><Settings className="size-4" />Account and usage</Link>
        <button className={item} onClick={async () => { close(); await signOut(); router.replace("/"); }}><LogOut className="size-4" />Sign out</button>
      </Dialog>
      <Dialog open={menu === "switch" || menu === "commands"} onClose={() => { if (menu !== "new") close(); }}
        title={menu === "commands" ? "Command menu" : "Switch projects"}>
        <input data-initial-focus className={inputClass} type="search" aria-label="Search projects" placeholder="Search projects"
          value={query} onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && matches[0]) { close(); router.push(`/projects/${matches[0].id}`); } }} />
        {!query && <>
          <Link href="/library" className={item} onClick={close}><Folders className="size-4" />All projects</Link>
          <button className={item} onClick={() => setMenu("new")}><Plus className="size-4" />New project</button>
          <Link href="/settings" className={item} onClick={close}><Settings className="size-4" />Account and usage</Link>
        </>}
        {loading && <Spinner />}
        {matches.map((p) => <Link className={cx(item, p.id === project?.id && "bg-pen-wash")} href={`/projects/${p.id}`} key={p.id} onClick={close}>{p.name}</Link>)}
        {!matches.length && !loading && <p className="p-3 text-ink-3">No matching projects.</p>}
      </Dialog>
      <NewProjectDialog open={menu === "new"} onClose={close} onCreated={async (id) => { await reload(); router.push(`/projects/${id}`); }} />
      <main className="min-w-0">{children}</main>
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
