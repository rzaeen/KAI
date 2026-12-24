import type { BotThread } from "../types";

export const THREAD_STATES = ["running", "needs", "done", "failed", "archived"] as const;
export type ThreadState = typeof THREAD_STATES[number];

export function normalizeThreadState(value: unknown, archived = false): ThreadState {
  if (archived) return "archived";
  const state = typeof value === "string" ? value.trim().toLowerCase() : "";
  if ((THREAD_STATES as readonly string[]).includes(state)) return state as ThreadState;
  return "done";
}

export function isThreadArchived(thread: BotThread | null | undefined): boolean {
  return Boolean(thread && (thread.archived || normalizeThreadState(thread.state, thread.archived) === "archived"));
}

export function threadStateTone(state: ThreadState): string {
  if (state === "running") return "badge-accent";
  if (state === "needs") return "badge-warn";
  if (state === "failed") return "badge-danger";
  if (state === "done") return "badge-ok";
  return "";
}

export function threadStateKey(state: ThreadState): "threadStateRunning" | "threadStateNeeds" | "threadStateDone" | "threadStateFailed" | "threadStateArchived" {
  if (state === "running") return "threadStateRunning";
  if (state === "needs") return "threadStateNeeds";
  if (state === "failed") return "threadStateFailed";
  if (state === "archived") return "threadStateArchived";
  return "threadStateDone";
}
