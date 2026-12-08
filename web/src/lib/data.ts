"use client";

import { supabase } from "./supabase";
import { PAPER_FIELDS, type Conversation, type Message, type Paper, type Project } from "./types";

function check<T>(res: { data: T | null; error: { message: string } | null }): T {
  if (res.error) throw new Error(res.error.message);
  return res.data as T;
}

export async function listProjects(): Promise<Project[]> {
  return check(await supabase().from("projects").select("*").order("is_public").order("updated_at", { ascending: false }));
}

export async function getProject(id: string): Promise<Project | null> {
  return check(await supabase().from("projects").select("*").eq("id", id).maybeSingle());
}

export async function createProject(name: string, description = ""): Promise<Project> {
  return check(await supabase().from("projects").insert({ name, description }).select().single());
}

export async function renameProject(id: string, name: string, description?: string): Promise<void> {
  const values: Record<string, string> = { name };
  if (description !== undefined) values.description = description;
  check(await supabase().from("projects").update(values).eq("id", id).select());
}

export async function deleteProject(id: string): Promise<void> {
  check(await supabase().from("projects").delete().eq("id", id).select());
}

export async function listPapers(projectId: string): Promise<Paper[]> {
  return check(
    await supabase().from("papers").select(PAPER_FIELDS).eq("project_id", projectId).order("created_at", { ascending: false }),
  );
}

export async function getPaper(id: string): Promise<Paper | null> {
  return check(await supabase().from("papers").select(PAPER_FIELDS).eq("id", id).maybeSingle());
}

export async function getPapers(ids: string[]): Promise<Paper[]> {
  if (!ids.length) return [];
  return check(await supabase().from("papers").select(PAPER_FIELDS).in("id", ids));
}

export async function getPages(id: string): Promise<string[]> {
  const row = check(await supabase().from("papers").select("pages").eq("id", id).maybeSingle()) as { pages: string[] } | null;
  return row?.pages ?? [];
}

export async function pdfUrl(path: string): Promise<string> {
  const { data, error } = await supabase().storage.from("papers").createSignedUrl(path, 3600);
  if (error || !data) throw new Error(error?.message ?? "The PDF couldn't be opened.");
  return data.signedUrl;
}

export async function listConversations(opts: { projectId?: string; paperId?: string }): Promise<Conversation[]> {
  let q = supabase().from("conversations").select("id,project_id,paper_id,title,updated_at").order("updated_at", { ascending: false }).limit(30);
  if (opts.paperId) q = q.eq("paper_id", opts.paperId);
  else if (opts.projectId) q = q.eq("project_id", opts.projectId).is("paper_id", null);
  return check(await q);
}

export async function listMessages(conversationId: string): Promise<Message[]> {
  return check(
    await supabase().from("messages").select("id,role,content,answer,created_at").eq("conversation_id", conversationId).order("created_at"),
  );
}

export async function deleteConversation(id: string): Promise<void> {
  check(await supabase().from("conversations").delete().eq("id", id).select());
}

export async function listReviews(projectId: string) {
  return check(
    await supabase().from("reviews").select("id,topic,created_at,data").eq("project_id", projectId).order("created_at", { ascending: false }).limit(20),
  ) as { id: string; topic: string; created_at: string; data: import("./types").LiteratureReview }[];
}

export async function usageThisHour(): Promise<Record<string, number>> {
  const since = new Date(Date.now() - 3600_000).toISOString();
  const rows = check(await supabase().from("usage_events").select("kind").gte("created_at", since)) as { kind: string }[];
  const out: Record<string, number> = {};
  for (const r of rows) out[r.kind] = (out[r.kind] ?? 0) + 1;
  return out;
}

export async function uploadPdf(userId: string, file: File): Promise<string> {
  const path = `${userId}/${crypto.randomUUID()}.pdf`;
  const { error } = await supabase().storage.from("papers").upload(path, file, { contentType: "application/pdf", upsert: false });
  if (error) throw new Error(error.message.includes("exceeded") ? "This PDF is larger than 25 MB." : error.message);
  return path;
}
