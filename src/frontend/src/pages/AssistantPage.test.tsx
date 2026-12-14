import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { askAssistant } from "../api/assistant";
import { ApiError } from "../api/client";
import type { AssistantReply } from "../types/api";
import { AssistantPage } from "./AssistantPage";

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

function ask(text: string) {
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
}

beforeEach(() => {
  mockedAsk.mockReset();
});
afterEach(cleanup);

describe("AssistantPage", () => {
  it("offers starter questions and says there is no memory", () => {
    render(<AssistantPage />);
    expect(screen.getByText(/What is the illustrative P1 response target\?/)).toBeInTheDocument();
    expect(screen.getByText(/no conversation memory/i)).toBeInTheDocument();
  });

  it("keeps Send disabled for a blank question", () => {
    render(<AssistantPage />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "   " } });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("shows the evidence and a clear notice when no Gemini key is configured", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantPage />);
    ask("Can't see my ticket?");

    expect(await screen.findByText(/no Gemini API key is configured/i)).toBeInTheDocument();
    expect(mockedAsk).toHaveBeenCalledWith("Can't see my ticket?");
    expect(screen.getByText("06_troubleshooting.md:1")).toBeInTheDocument();
    expect(screen.getByText(/similarity 0\.591 · keyword 4\.20/)).toBeInTheDocument();
    expect(screen.getByText(/Hybrid retrieval · top 6 · similarity threshold 0\.20/)).toBeInTheDocument();
    expect(screen.getByText("Retrieved evidence (2)")).toBeInTheDocument();
  });

  it("shows a grounded answer and marks only the cited chunk", async () => {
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
    render(<AssistantPage />);
    ask("Can't see my ticket?");

    expect(await screen.findByText("Check account, membership and filters.")).toBeInTheDocument();
    expect(screen.getByText("Grounded")).toBeInTheDocument();
    expect(screen.getAllByText("Cited")).toHaveLength(1);
    const cited = screen.getByText("06_troubleshooting.md:1").closest("li") as HTMLElement;
    expect(within(cited).getByText("Cited")).toBeInTheDocument();
  });

  it("explains a rejected answer instead of showing the model's text", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        answer: {
          status: "insufficient",
          answer: "The support knowledge base does not contain enough information to answer this question.",
          citations: [],
          reason: "invalid_citation",
        },
        answer_error: null,
      }),
    );
    render(<AssistantPage />);
    ask("anything");

    expect(await screen.findByText("Not enough evidence")).toBeInTheDocument();
    expect(screen.getByText(/cited a source that was not retrieved/i)).toBeInTheDocument();
    expect(screen.queryByText("Cited")).not.toBeInTheDocument();
  });

  it("says when no chunk passed the threshold", async () => {
    mockedAsk.mockResolvedValue(
      reply({
        evidence_found: false,
        evidence: [],
        answer: {
          status: "insufficient",
          answer: "The support knowledge base does not contain enough information to answer this question.",
          citations: [],
          reason: "no_evidence",
        },
        answer_error: null,
      }),
    );
    render(<AssistantPage />);
    ask("What is the weather in Paris?");

    expect(await screen.findByText(/No chunk passed the similarity threshold for this question/)).toBeInTheDocument();
    expect(screen.getByText("Retrieved evidence (0)")).toBeInTheDocument();
  });

  it("shows an API error as an alert", async () => {
    mockedAsk.mockRejectedValue(
      new ApiError(503, {
        error: "knowledge_base_unavailable",
        message: "Knowledge base index is not built.",
      }),
    );
    render(<AssistantPage />);
    ask("anything");

    expect(await screen.findByRole("alert")).toHaveTextContent("Knowledge base index is not built.");
  });

  it("sends on Enter but not on Shift+Enter", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantPage />);
    const box = screen.getByLabelText("Your question");
    fireEvent.change(box, { target: { value: "first" } });

    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(mockedAsk).not.toHaveBeenCalled();

    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(mockedAsk).toHaveBeenCalledWith("first"));
  });

  it("sends a starter question when it is clicked", async () => {
    mockedAsk.mockResolvedValue(reply());
    render(<AssistantPage />);
    fireEvent.click(screen.getByRole("button", { name: /illustrative P1 response target/ }));

    await waitFor(() =>
      expect(mockedAsk).toHaveBeenCalledWith("What is the illustrative P1 response target?"),
    );
  });
});
