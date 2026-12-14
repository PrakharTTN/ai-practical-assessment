import { apiFetch } from "./client";
import type { AssistantReply } from "../types/api";

export async function askAssistant(question: string): Promise<AssistantReply> {
  return apiFetch<AssistantReply>("/api/assistant/ask", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}
