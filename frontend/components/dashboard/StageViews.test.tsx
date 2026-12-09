import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { StageRecord } from "@/lib/types";
import { StageList } from "./StageViews";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function stage(name: string, details: Record<string, unknown>): StageRecord {
  return { stage: name, elapsed_ms: 12.5, method: "image_storage", provider: "local", details };
}

function toggle(disclosure: HTMLDetailsElement, open: boolean) {
  disclosure.open = open;
  fireEvent(disclosure, new Event("toggle"));
}

describe("StageList", () => {
  it("generates JSON only for an expanded stage and reuses it on reopen", async () => {
    const stringify = vi.spyOn(JSON, "stringify");
    const stages = [stage("first", { images: 1 }), stage("second", { images: 2 })];
    const { container } = render(<StageList stages={stages} />);

    expect(stringify).not.toHaveBeenCalled();
    expect(container.querySelectorAll("details")).toHaveLength(2);
    expect(container.querySelectorAll("pre")).toHaveLength(0);
    expect(screen.getAllByText("image_storage")).toHaveLength(2);
    expect(screen.getAllByText("local")).toHaveLength(2);
    expect(screen.getByText("images=1")).toBeTruthy();
    expect(screen.getAllByText("12.5 ms")).toHaveLength(2);

    const disclosures = container.querySelectorAll("details");
    toggle(disclosures[0], true);
    await waitFor(() => expect(container.querySelectorAll("pre")).toHaveLength(1));
    expect(stringify).toHaveBeenCalledTimes(1);
    expect(stringify).toHaveBeenLastCalledWith(stages[0].details, null, 2);
    expect(container.querySelector("pre")?.textContent).toContain('"images": 1');

    toggle(disclosures[0], false);
    toggle(disclosures[0], true);
    expect(stringify).toHaveBeenCalledTimes(1);

    toggle(disclosures[1], true);
    await waitFor(() => expect(container.querySelectorAll("pre")).toHaveLength(2));
    expect(stringify).toHaveBeenCalledTimes(2);
    expect(stringify).toHaveBeenLastCalledWith(stages[1].details, null, 2);
    expect(disclosures[1].querySelector("pre")?.textContent).toContain('"images": 2');
  });

  it("shows full, returned and omitted counts when the detail is truncated", () => {
    render(
      <StageList
        stages={[stage("storage", { action: "put" })]}
        stageCount={205}
        returnedStageCount={200}
        omittedStageCount={5}
      />,
    );

    expect(screen.getByText("Showing first 200 of 205 stages; 5 omitted.")).toBeTruthy();
  });

  it("keeps the empty-state behavior and hides the notice for complete details", () => {
    render(<StageList stages={[]} stageCount={0} returnedStageCount={0} omittedStageCount={0} />);

    expect(screen.getByText("No stages recorded.")).toBeTruthy();
    expect(screen.queryByText(/Showing first/)).toBeNull();
  });
});
