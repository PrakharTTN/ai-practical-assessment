import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { askAssistant } from "../api/assistant";
import { ApiError } from "../api/client";
import type { AssistantReply } from "../types/api";
import { AssistantWidget } from "./AssistantWidget";

vi.mock("../api/assistant", () => ({ askAssistant: vi.fn() }));
const mockedAsk = vi.mocked(askAssistant);

const RETRIEVAL = { mode: "hybrid", top_k: 6, min_score: 0.2 } as const;

const EVIDENCE = [
  {
    chunk_id: "06_troubleshooting.md:1",
    source: "06_troubleshooting.md",
    section: "Troubleshooting Guide",
    text: "**Ticket not visible:** Check account, project membership and filters.",
    score: 0.5905,
    keyword_score: 4.2,
  },
  {
    chunk_id: "07_faq.md:1",
    source: "07_faq.md",
    section: "Support Ticket System FAQ",
    text: "**How do I find a ticket?** Search by identifier.",
    score: 0.41,
    keyword_score: 1.1,
  },
];

function reply(overrides: Partial<AssistantReply> = {}): AssistantReply {
  return {
    question: "q",
    retrieval: RETRIEVAL,
    evidence_found: true,
    evidence: EVIDENCE,
    answer: null,
    answer_error: "llm_not_configured",
    ...overrides,
  };
}

function openChat() {
  fireEvent.click(screen.getByRole("button", { name: "Open assistant" }));
}

function ask(text: string) {
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

beforeEach(() => {
  mockedAsk.mockReset();
});
afterEach(cleanup);

describe("AssistantWidget", () => {
  it("stays closed until the corner button is pressed, then shows a welcome message", () => {
    render(<AssistantWidget />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText(/How can I help you/)).not.toBeInTheDocument();

    openChat();

    expect(screen.getByRole("dialog", { name: "AI assistant" })).toBeInTheDocument();
    expect(screen.getByText("Welcome to the AI assistant. How can I help you?")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /illustrative P1/ })).not.toBeInTheDocument();
  });

  it("closes from the panel and from the corner button", () => {
    render(<AssistantWidget />);
    openChat();
    fireEvent.click(screen.getAllByRole("button", { name: "Close assistant" })[0]);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open assistant" }));
    fireEvent.click(screen.getByRole("button", { name: "Close assistant", expanded: true }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("keeps Send disabled for a blank question", () => {
    render(<AssistantWidget />);
    openChat();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "   " } });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("shows only the reply, not the documents or scores behind it", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        answer: {
          status: "grounded",
          answer: "Check account, membership and filters.",
          citations: ["06_troubleshooting.md:1"],
          reason: null,
        },
        answer_error: null,
      }),
    );
    render(<AssistantWidget />);
    openChat();
    ask("Can't see my ticket?");

    expect(await screen.findByText("Check account, membership and filters.")).toBeInTheDocument();
    expect(mockedAsk).toHaveBeenCalledWith("Can't see my ticket?");
    expect(screen.queryByText("06_troubleshooting.md:1")).not.toBeInTheDocument();
    expect(screen.queryByText(/Retrieved evidence/)).not.toBeInTheDocument();
    expect(screen.queryByText(/similarity/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Grounded")).not.toBeInTheDocument();
  });

  it("shows a greeting as a normal message", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        evidence: [],
        evidence_found: false,
        answer: {
          status: "chat",
          answer: "Hello. What would you like to know?",
          citations: [],
          reason: null,
        },
        answer_error: null,
      }),
    );
    render(<AssistantWidget />);
    openChat();
    ask("Hi");

    expect(await screen.findByText("Hello. What would you like to know?")).toBeInTheDocument();
    expect(screen.queryByText(/documentation/i)).not.toBeInTheDocument();
  });

  it("shows an unanswerable question as a plain sentence", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        evidence_found: false,
        evidence: [],
        answer: {
          status: "insufficient",
          answer: "I don't have an answer for that. I can help with ticket statuses and troubleshooting.",
          citations: [],
          reason: "no_evidence",
        },
        answer_error: null,
      }),
    );
    render(<AssistantWidget />);
    openChat();
    ask("What is the weather in Paris?");

    expect(
      await screen.findByText(/I don't have an answer for that/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/knowledge base/i)).not.toBeInTheDocument();
  });

  it("shows an API error as an alert", async () => {
    mockedAsk.mockRejectedValue(
      new ApiError(503, {
        error: "knowledge_base_unavailable",
        message: "Knowledge base index is not built.",
      }),
    );
    render(<AssistantWidget />);
    openChat();
    ask("anything");

    expect(await screen.findByRole("alert")).toHaveTextContent("Knowledge base index is not built.");
  });

  it("sends on Enter but not on Shift+Enter", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantWidget />);
    openChat();
    const box = screen.getByLabelText("Your question");
    fireEvent.change(box, { target: { value: "first" } });

    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(mockedAsk).not.toHaveBeenCalled();

    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(mockedAsk).toHaveBeenCalledWith("first"));
  });
});
