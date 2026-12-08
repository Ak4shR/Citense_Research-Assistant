"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { apiPost } from "./api";
import { useAuth } from "./auth";
import { createProject, listProjects } from "./data";
import type { Project } from "./types";

type ProjectsState = {
  projects: Project[];
  mine: Project[];
  demo: Project[];
  loading: boolean;
  error: Error | null;
  preparingDemo: boolean;
  reload: () => Promise<void>;
};

const Ctx = createContext<ProjectsState | null>(null);

export function ProjectsProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [preparingDemo, setPreparingDemo] = useState(false);
  const bootstrap = useRef<Promise<Project[]> | null>(null);

  const reload = useCallback(async () => {
    try {
      setProjects(await listProjects());
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    // runs once per sign-in even if the effect is re-run (React strict mode): later runs await the same work
    bootstrap.current ??= (async () => {
      let list = await listProjects();
      // a first project for new people, so there's always somewhere to add papers
      if (!list.some((p) => p.owner === user.id)) {
        try {
          await createProject("My research", "");
          list = await listProjects();
        } catch {
          /* shown as an empty state instead */
        }
      }
      // the shared demo library is built the first time anyone needs it
      if (!list.some((p) => p.is_public)) {
        setPreparingDemo(true);
        apiPost("/v1/demo/seed", {})
          .then(() => reload())
          .catch(() => {})
          .finally(() => setPreparingDemo(false));
      }
      return list;
    })();
    bootstrap.current
      .then((list) => alive && setProjects(list))
      .catch((e) => alive && setError(e as Error))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [user, reload]);

  const mine = projects.filter((p) => !p.is_public);
  const demo = projects.filter((p) => p.is_public);
  return <Ctx.Provider value={{ projects, mine, demo, loading, error, preparingDemo, reload }}>{children}</Ctx.Provider>;
}

export function useProjects(): ProjectsState {
  const c = useContext(Ctx);
  if (!c) throw new Error("useProjects must be used inside <ProjectsProvider>");
  return c;
}
