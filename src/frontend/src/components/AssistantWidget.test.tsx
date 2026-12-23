import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { askAssistant, decideAction } from "../api/assistant";
import { ApiError } from "../api/client";
import type { AssistantReply } from "../types/api";
import { AssistantWidget } from "./AssistantWidget";

vi.mock("../api/assistant", () => ({ askAssistant: vi.fn(), decideAction: vi.fn() }));
vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: 1, name: "Test Agent", email: "agent@example.com", role: "agent" as const },
    token: "t",
    isAuthenticated: true,
    isAdmin: false,
    loading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));
const mockedAsk = vi.mocked(askAssistant);
const mockedDecide = vi.mocked(decideAction);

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
    choices: [],
    proposal: null,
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
  mockedDecide.mockReset();
});
afterEach(cleanup);

describe("AssistantWidget", () => {
  it("stays closed until the corner button is pressed, then shows a welcome message", () => {
    render(<AssistantWidget />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText(/How can I help you/)).not.toBeInTheDocument();

    openChat();

    expect(screen.getByRole("dialog", { name: "AI assistant" })).toBeInTheDocument();
    expect(screen.getByText(/What would you like to know/)).toBeInTheDocument();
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
    expect(mockedAsk.mock.calls[0][0]).toBe("Can't see my ticket?");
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

  it("lists matching people by email and keeps the one you click", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        evidence: [],
        evidence_found: false,
        answer: {
          status: "chat",
          answer: 'I found 2 people matching "john". Choose one.',
          citations: [],
          reason: null,
        },
        answer_error: null,
        choices: [
          { id: 4, name: "John Adams", email: "john.adams@example.com", role: "agent" },
          { id: 5, name: "John Baker", email: "john.baker@example.com", role: "agent" },
        ],
      }),
    );
    render(<AssistantWidget />);
    openChat();
    ask("john");

    expect(await screen.findByRole("button", { name: /John Adams/ })).toBeInTheDocument();
    expect(screen.getByText("john.baker@example.com")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /John Baker/ }));

    expect(screen.getByText("Using John Baker (john.baker@example.com).")).toBeInTheDocument();
    expect(screen.getByText(/Assignee: John Baker \(john.baker@example.com\)/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /John Adams/ })).toBeDisabled();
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
    await waitFor(() => expect(mockedAsk.mock.calls[0][0]).toBe("first"));
  });

  it("sends the conversation id, and the chosen assignee id, with each question", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantWidget />);
    openChat();
    ask("first question");

    await waitFor(() => expect(mockedAsk).toHaveBeenCalledTimes(1));
    const [, conversationId, assigneeId] = mockedAsk.mock.calls[0];
    expect(conversationId).toEqual(expect.any(String));
    expect(assigneeId).toBeNull();
  });

  it("shows a proposal with Confirm and Cancel, and confirming applies it", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        answer: { status: "chat", answer: "I've prepared the ticket. Confirm to create it.", citations: [], reason: null },
        answer_error: null,
        proposal: { pending_id: "p-1", summary: 'Create ticket "Printer" at P2' },
      }),
    );
    mockedDecide.mockResolvedValue({ ok: true, message: "Created ticket 9 at P2." });
    render(<AssistantWidget />);
    openChat();
    ask("make a ticket");

    expect(await screen.findByText('Create ticket "Printer" at P2')).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Created ticket 9 at P2.")).toBeInTheDocument();
    expect(mockedDecide).toHaveBeenCalledWith("p-1", expect.any(String), "confirm");
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(screen.getByText("Confirmed.")).toBeInTheDocument();
  });

  it("answers a waiting proposal with a typed yes, without asking the model", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        answer: { status: "chat", answer: "Waiting for you.", citations: [], reason: null },
        answer_error: null,
        proposal: { pending_id: "p-2", summary: "Change ticket 4 to resolved" },
      }),
    );
    mockedDecide.mockResolvedValue({ ok: true, message: "Ticket 4 is now resolved." });
    render(<AssistantWidget />);
    openChat();
    ask("resolve ticket 4");
    expect(await screen.findByText("Change ticket 4 to resolved")).toBeInTheDocument();

    ask("yes");

    await waitFor(() => expect(mockedDecide).toHaveBeenCalledWith("p-2", expect.any(String), "confirm"));
    expect(mockedAsk).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Ticket 4 is now resolved.")).toBeInTheDocument();
  });

  it("cancels a waiting proposal with a typed no", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        answer: { status: "chat", answer: "Waiting for you.", citations: [], reason: null },
        answer_error: null,
        proposal: { pending_id: "p-3", summary: "Add a comment on ticket 4" },
      }),
    );
    mockedDecide.mockResolvedValue({ ok: true, message: "Cancelled. Nothing was changed." });
    render(<AssistantWidget />);
    openChat();
    ask("comment on ticket 4");
    expect(await screen.findByText("Add a comment on ticket 4")).toBeInTheDocument();

    ask("no");

    await waitFor(() => expect(mockedDecide).toHaveBeenCalledWith("p-3", expect.any(String), "cancel"));
    expect(await screen.findByText("Cancelled. Nothing was changed.")).toBeInTheDocument();
  });

  it("does not treat yes as a decision when nothing is waiting", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantWidget />);
    openChat();
    ask("yes");

    await waitFor(() => expect(mockedAsk).toHaveBeenCalledTimes(1));
    expect(mockedDecide).not.toHaveBeenCalled();
  });
});
