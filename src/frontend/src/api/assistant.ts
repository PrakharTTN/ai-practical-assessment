import { apiFetch } from "./client";
import type { ActionResult, AssistantReply } from "../types/api";

export async function askAssistant(
  question: string,
  conversationId: string,
  assigneeId: number | null,
): Promise<AssistantReply> {
  return apiFetch<AssistantReply>("/api/assistant/ask", {
    method: "POST",
    body: JSON.stringify({ question, conversation_id: conversationId, assignee_id: assigneeId }),
  });
}

export async function decideAction(
  pendingId: string,
  conversationId: string,
  decision: "confirm" | "cancel",
): Promise<ActionResult> {
  return apiFetch<ActionResult>(`/api/assistant/actions/${encodeURIComponent(pendingId)}`, {
    method: "POST",
    body: JSON.stringify({ conversation_id: conversationId, decision }),
  });
}
