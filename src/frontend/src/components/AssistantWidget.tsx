import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { askAssistant } from "../api/assistant";
import { ApiError } from "../api/client";
import type { AssistantReply } from "../types/api";

type Message =
  | { id: number; role: "user"; text: string }
  | { id: number; role: "assistant"; reply: AssistantReply }
  | { id: number; role: "error"; text: string };

const WELCOME = "Welcome to the AI assistant. How can I help you?";
// A fast reply feels scripted. Hold the answer until at least a second has passed.
// Tests skip the wait; Vitest sets VITEST.
const REPLY_PAUSE_MS = import.meta.env.VITEST ? 0 : 1000;

const UNAVAILABLE = "I couldn't get an answer just now. Please try again.";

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

export function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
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

  async function send(question: string) {
    const text = question.trim();
    if (!text || sending) return;

    setDraft("");
    setSending(true);
    setMessages((prev) => [...prev, { id: nextId.current++, role: "user", text }]);
    const started = Date.now();
    const hold = () => {
      const remaining = REPLY_PAUSE_MS - (Date.now() - started);
      return remaining > 0 ? new Promise((resolve) => setTimeout(resolve, remaining)) : Promise.resolve();
    };
    try {
      const reply = await askAssistant(text);
      await hold();
      setMessages((prev) => [...prev, { id: nextId.current++, role: "assistant", reply }]);
    } catch (err) {
      const message =
        err instanceof ApiError ? err.body.message : "Could not reach the server.";
      await hold();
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
              return (
                <div key={m.id} className="chat-row chat-row-assistant">
                  <span className="chat-avatar" aria-hidden="true">
                    <FaceIcon />
                  </span>
                  <div className="chat-message chat-message-assistant">{replyText(m.reply)}</div>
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
