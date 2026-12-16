import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { askAssistant, decideAction } from "../api/assistant";
import { ApiError } from "../api/client";
import type { AssistantProposal, AssistantReply, PersonChoice } from "../types/api";

type Message =
  | { id: number; role: "user"; text: string }
  | {
      id: number;
      role: "assistant";
      reply: AssistantReply;
      pickedId?: number;
      decision?: "confirmed" | "cancelled";
    }
  | { id: number; role: "notice"; text: string }
  | { id: number; role: "error"; text: string };

const WELCOME = "Welcome to the AI assistant. How can I help you?";
// A fast reply feels scripted. Hold the answer until at least a second has passed.
// Tests skip the wait; Vitest sets VITEST.
const REPLY_PAUSE_MS = import.meta.env.VITEST ? 0 : 1000;

const UNAVAILABLE = "I couldn't get an answer just now. Please try again.";
const YES_WORDS = new Set(["yes", "y", "confirm"]);
const NO_WORDS = new Set(["no", "n", "cancel"]);

function FaceIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <circle cx="9" cy="10" r="1" fill="currentColor" stroke="none" />
      <circle cx="15" cy="10" r="1" fill="currentColor" stroke="none" />
      <path d="M8.5 14.2c1.1 1.5 5.9 1.5 7 0" strokeLinecap="round" />
    </svg>
  );
}

function replyText(reply: AssistantReply): string {
  if (reply.answer?.answer) return reply.answer.answer;
  return UNAVAILABLE;
}

// While a change is waiting, a typed "yes" or "no" answers it. It never goes to the model.
function decisionFor(text: string): "confirm" | "cancel" | null {
  const word = text.trim().toLowerCase().replace(/[.!]+$/, "");
  if (YES_WORDS.has(word)) return "confirm";
  if (NO_WORDS.has(word)) return "cancel";
  return null;
}

function pauseFrom(started: number): Promise<void> {
  const remaining = REPLY_PAUSE_MS - (Date.now() - started);
  return remaining > 0 ? new Promise((resolve) => setTimeout(resolve, remaining)) : Promise.resolve();
}

export function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [assignee, setAssignee] = useState<PersonChoice | null>(null);
  const [openProposal, setOpenProposal] = useState<AssistantProposal | null>(null);
  // One id per panel. A change proposed here can only be confirmed from this conversation.
  const [conversationId] = useState(() => crypto.randomUUID());
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!open) return;
    endRef.current?.scrollIntoView?.({ block: "end" });
    inputRef.current?.focus();
  }, [open, messages, sending]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  async function decide(proposal: AssistantProposal, decision: "confirm" | "cancel") {
    setSending(true);
    const started = Date.now();
    try {
      const result = await decideAction(proposal.pending_id, conversationId, decision);
      await pauseFrom(started);
      const outcome: "confirmed" | "cancelled" = decision === "confirm" ? "confirmed" : "cancelled";
      setOpenProposal(null);
      setMessages((prev) => [
        ...prev.map((m) =>
          m.role === "assistant" && m.reply.proposal?.pending_id === proposal.pending_id
            ? { ...m, decision: outcome }
            : m,
        ),
        { id: nextId.current++, role: "notice", text: result.message },
      ]);
    } catch (err) {
      const message = err instanceof ApiError ? err.body.message : "Could not reach the server.";
      await pauseFrom(started);
      // An API answer (for example "already resolved" or "expired") ends the proposal.
      // A network failure keeps it, so the user can try again.
      if (err instanceof ApiError) setOpenProposal(null);
      setMessages((prev) => [...prev, { id: nextId.current++, role: "error", text: message }]);
    } finally {
      setSending(false);
    }
  }

  async function send(question: string) {
    const text = question.trim();
    if (!text || sending) return;

    setDraft("");
    setMessages((prev) => [...prev, { id: nextId.current++, role: "user", text }]);

    const decision = openProposal ? decisionFor(text) : null;
    if (openProposal && decision) {
      await decide(openProposal, decision);
      return;
    }

    setSending(true);
    const started = Date.now();
    try {
      const reply = await askAssistant(text, conversationId, assignee?.id ?? null);
      await pauseFrom(started);
      if (reply.proposal) setOpenProposal(reply.proposal);
      setMessages((prev) => [...prev, { id: nextId.current++, role: "assistant", reply }]);
    } catch (err) {
      const message = err instanceof ApiError ? err.body.message : "Could not reach the server.";
      await pauseFrom(started);
      setMessages((prev) => [...prev, { id: nextId.current++, role: "error", text: message }]);
    } finally {
      setSending(false);
    }
  }

  function choose(messageId: number, person: PersonChoice) {
    setAssignee(person);
    setMessages((prev) =>
      prev.map((m) => (m.role === "assistant" && m.id === messageId ? { ...m, pickedId: person.id } : m)),
    );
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
    <>
      {open && (
        <section className="chat-widget" role="dialog" aria-label="AI assistant">
          <header className="chat-widget-header">
            <h2>AI assistant</h2>
            <button
              type="button"
              className="chat-widget-close"
              onClick={() => setOpen(false)}
              aria-label="Close assistant"
            >
              ×
            </button>
          </header>

          <div className="chat-thread" aria-live="polite">
            <div className="chat-row chat-row-assistant">
              <span className="chat-avatar" aria-hidden="true">
                <FaceIcon />
              </span>
              <div className="chat-message chat-message-assistant">{WELCOME}</div>
            </div>

            {messages.map((m) => {
              if (m.role === "user") {
                return (
                  <div key={m.id} className="chat-row chat-row-user">
                    <div className="chat-message chat-message-user">{m.text}</div>
                    <span className="chat-avatar chat-avatar-user" aria-hidden="true">
                      <FaceIcon />
                    </span>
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
              if (m.role === "notice") {
                return (
                  <div key={m.id} className="chat-row chat-row-assistant">
                    <span className="chat-avatar" aria-hidden="true">
                      <FaceIcon />
                    </span>
                    <div className="chat-message chat-message-assistant">{m.text}</div>
                  </div>
                );
              }

              const picked = m.reply.choices.find((person) => person.id === m.pickedId);
              const proposal = m.reply.proposal;
              const isOpen = proposal !== null && openProposal?.pending_id === proposal.pending_id;
              return (
                <div key={m.id} className="chat-row chat-row-assistant">
                  <span className="chat-avatar" aria-hidden="true">
                    <FaceIcon />
                  </span>
                  <div className="chat-message chat-message-assistant">
                    {replyText(m.reply)}
                    {m.reply.choices.length > 0 && (
                      <div className="chat-choices">
                        {m.reply.choices.map((person) => (
                          <button
                            key={person.id}
                            type="button"
                            className="chat-choice"
                            aria-pressed={m.pickedId === person.id}
                            disabled={m.pickedId != null}
                            onClick={() => choose(m.id, person)}
                          >
                            <strong>{person.name}</strong>
                            <span>{person.email}</span>
                          </button>
                        ))}
                      </div>
                    )}
                    {picked && (
                      <p className="chat-choice-picked">
                        Using {picked.name} ({picked.email}).
                      </p>
                    )}
                    {proposal && (
                      <div className="chat-proposal">
                        <p className="chat-proposal-summary">{proposal.summary}</p>
                        {m.decision ? (
                          <p className="chat-proposal-state">
                            {m.decision === "confirmed" ? "Confirmed." : "Cancelled."}
                          </p>
                        ) : isOpen ? (
                          <>
                            <div className="chat-proposal-actions">
                              <button
                                type="button"
                                className="btn btn-primary"
                                disabled={sending}
                                onClick={() => void decide(proposal, "confirm")}
                              >
                                Confirm
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost"
                                disabled={sending}
                                onClick={() => void decide(proposal, "cancel")}
                              >
                                Cancel
                              </button>
                            </div>
                            <p className="chat-proposal-hint">Or type yes or no.</p>
                          </>
                        ) : null}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}

            {sending && (
              <div className="chat-row chat-row-assistant">
                <span className="chat-avatar" aria-hidden="true">
                  <FaceIcon />
                </span>
                <div className="chat-message chat-message-pending">One moment…</div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          {assignee && (
            <div className="chat-assignee">
              <span>
                Assignee: {assignee.name} ({assignee.email})
              </span>
              <button type="button" onClick={() => setAssignee(null)}>
                Clear
              </button>
            </div>
          )}

          <form className="chat-form" onSubmit={handleSubmit}>
            <label htmlFor="chat-input" className="sr-only">
              Your question
            </label>
            <textarea
              id="chat-input"
              ref={inputRef}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask a question…"
              maxLength={1000}
              rows={2}
              disabled={sending}
            />
            <button type="submit" className="btn btn-primary" disabled={sending || !draft.trim()}>
              {sending ? "…" : "Send"}
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className="chat-launcher"
        aria-label={open ? "Close assistant" : "Open assistant"}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <FaceIcon />
      </button>
    </>
  );
}
