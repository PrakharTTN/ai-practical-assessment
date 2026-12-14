import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { askAssistant } from "../api/assistant";
import { ApiError } from "../api/client";
import type {
  AssistantAnswerError,
  AssistantAnswerStatus,
  AssistantReply,
} from "../types/api";

type Message =
  | { id: number; role: "user"; text: string }
  | { id: number; role: "assistant"; reply: AssistantReply }
  | { id: number; role: "error"; text: string };

const SUGGESTIONS = [
  "What is the illustrative P1 response target?",
  "A user says they can't see their ticket. What should I check?",
  "What is the difference between a public comment and an internal note?",
  "How do I reset a user's password?",
  "What is the weather in Paris?",
];

const STATUS_LABEL: Record<AssistantAnswerStatus, string> = {
  grounded: "Grounded",
  partial: "Partially answered",
  insufficient: "Not enough evidence",
};

const STATUS_BADGE: Record<AssistantAnswerStatus, string> = {
  grounded: "badge-resolved",
  partial: "badge-in_progress",
  insufficient: "badge-closed",
};

const ANSWER_ERROR_TEXT: Record<AssistantAnswerError, string> = {
  llm_not_configured:
    "Answer generation is off: no Gemini API key is configured. The retrieved evidence below is what the model would receive.",
  llm_unavailable:
    "The model could not be reached, so there is no answer. The retrieved evidence is shown below.",
  malformed_response:
    "The model returned an unusable reply, so no answer is shown. The retrieved evidence is shown below.",
};

const REASON_TEXT: Record<string, string> = {
  no_evidence:
    "No chunk passed the similarity threshold, so the model was not called.",
  invalid_citation:
    "The model cited a source that was not retrieved, so its answer was rejected.",
  no_citations:
    "The model answered without citing any source, so its answer was rejected.",
  empty_answer: "The model returned an empty answer, so it was rejected.",
};

function AssistantMessage({ reply }: { reply: AssistantReply }) {
  const cited = new Set(reply.answer?.citations ?? []);
  const { answer, answer_error: answerError } = reply;

  return (
    <div className="chat-message chat-message-assistant">
      <div className="chat-answer">
        {answer && (
          <>
            <span className={`badge ${STATUS_BADGE[answer.status]}`}>
              {STATUS_LABEL[answer.status]}
            </span>
            <p className="chat-answer-text">{answer.answer}</p>
            {answer.reason && (
              <p className="meta-text">
                {REASON_TEXT[answer.reason] ?? `Answer replaced (${answer.reason}).`}
              </p>
            )}
          </>
        )}
        {answerError && <p className="chat-notice">{ANSWER_ERROR_TEXT[answerError]}</p>}
      </div>

      <p className="meta-text chat-retrieval-line">
        {reply.retrieval.mode === "hybrid" ? "Hybrid" : "Dense"} retrieval · top{" "}
        {reply.retrieval.top_k} · similarity threshold {reply.retrieval.min_score.toFixed(2)}
      </p>

      <details open className="chat-evidence-block">
        <summary>Retrieved evidence ({reply.evidence.length})</summary>
        {reply.evidence.length === 0 ? (
          <p className="meta-text">
            No chunk passed the similarity threshold for this question.
          </p>
        ) : (
          <ol className="chat-evidence-list">
            {reply.evidence.map((chunk, index) => {
              const isCited = cited.has(chunk.chunk_id);
              return (
                <li
                  key={chunk.chunk_id}
                  className={isCited ? "chat-evidence chat-evidence-cited" : "chat-evidence"}
                >
                  <div className="chat-evidence-head">
                    <span className="chat-evidence-rank">#{index + 1}</span>
                    <code className="chat-evidence-id">{chunk.chunk_id}</code>
                    {isCited && <span className="badge badge-resolved">Cited</span>}
                    <span className="meta-text">
                      similarity {chunk.score.toFixed(3)} · keyword{" "}
                      {chunk.keyword_score.toFixed(2)}
                    </span>
                  </div>
                  <p className="meta-text chat-evidence-section">{chunk.section}</p>
                  <pre className="chat-evidence-text">{chunk.text}</pre>
                </li>
              );
            })}
          </ol>
        )}
      </details>
    </div>
  );
}

export function AssistantPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  async function send(question: string) {
    const text = question.trim();
    if (!text || sending) return;

    setDraft("");
    setSending(true);
    setMessages((prev) => [...prev, { id: nextId.current++, role: "user", text }]);
    try {
      const reply = await askAssistant(text);
      setMessages((prev) => [...prev, { id: nextId.current++, role: "assistant", reply }]);
    } catch (err) {
      const message =
        err instanceof ApiError ? err.body.message : "Could not reach the server.";
      setMessages((prev) => [...prev, { id: nextId.current++, role: "error", text: message }]);
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void send(draft);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send(draft);
    }
  }

  return (
    <div className="page-content chat-page">
      <div className="page-header">
        <div>
          <h2>Knowledge Assistant</h2>
          <p className="page-subtitle">
            Ask about the support process. Answers come from the knowledge base, not from live
            ticket data. Each question is answered on its own; there is no conversation memory
            yet.
          </p>
        </div>
      </div>

      <section className="panel chat-panel">
        <div className="chat-thread" aria-live="polite">
          {messages.length === 0 && (
            <div className="chat-empty">
              <p>Try a question:</p>
              <div className="chat-suggestions">
                {SUGGESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => void send(q)}
                    disabled={sending}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => {
            if (m.role === "user") {
              return (
                <div key={m.id} className="chat-message chat-message-user">
                  {m.text}
                </div>
              );
            }
            if (m.role === "error") {
              return (
                <div key={m.id} className="chat-message chat-message-error" role="alert">
                  {m.text}
                </div>
              );
            }
            return <AssistantMessage key={m.id} reply={m.reply} />;
          })}

          {sending && <div className="chat-message chat-message-pending">Searching the knowledge base…</div>}
          <div ref={endRef} />
        </div>

        <form className="chat-form" onSubmit={handleSubmit}>
          <label htmlFor="chat-input" className="sr-only">
            Your question
          </label>
          <textarea
            id="chat-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask a question… (Enter to send, Shift+Enter for a new line)"
            maxLength={1000}
            rows={2}
            disabled={sending}
          />
          <button type="submit" className="btn btn-primary" disabled={sending || !draft.trim()}>
            {sending ? "Searching…" : "Send"}
          </button>
        </form>
      </section>
    </div>
  );
}
