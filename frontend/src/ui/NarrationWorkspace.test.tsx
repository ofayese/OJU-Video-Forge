import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ApiClient } from "../api/client";
import type { NarrationResult } from "../api/types";
import { NarrationTimingPanel, NarrationWorkspace, narrationVideo, safeHref } from "./NarrationWorkspace";

function result(stage = "awaiting_review"): NarrationResult {
  return {
    id: "narration", project_id: "project", media_id: "source", job_id: "current",
    stage, error: null, revision: 2, approved_revision: 2, script: [], analysis: {},
    options: {}, artifacts: [
      { id: "old-video", job_id: "old", filename: "video.mp4", media_type: "video/mp4", sha256: "a", size_bytes: 10, script_revision: 1 },
      { id: "new-video", job_id: "current", filename: "video.mp4", media_type: "video/mp4", sha256: "b", size_bytes: 12, script_revision: 2 },
    ],
  };
}

describe("source narration", () => {
  it("allows same-origin downloads and rejects unsafe or cross-origin destinations", () => {
    const origin = "https://forge.example";
    expect(safeHref("blob:https://forge.example/123", origin)).toBe("blob:https://forge.example/123");
    expect(safeHref("/v1/artifacts/123", origin)).toBe("https://forge.example/v1/artifacts/123");
    expect(safeHref("https://forge.example/v1/artifacts/123", origin))
      .toBe("https://forge.example/v1/artifacts/123");
    expect(safeHref("https://other.example/file", origin)).toBeUndefined();
    expect(safeHref("blob:https://other.example/123", origin)).toBeUndefined();
    expect(safeHref("javascript:alert(1)", origin)).toBeUndefined();
    expect(safeHref("data:text/html,unsafe", origin)).toBeUndefined();
    expect(safeHref("blob:https://forge.example/123", undefined)).toBeUndefined();
  });
  it("only selects a completed artifact from the current narration job", () => {
    expect(narrationVideo(result())?.id).toBe("new-video");
    expect(narrationVideo(result("awaiting_script_approval"))).toBeUndefined();
    expect(narrationVideo(result("failed"))).toBeUndefined();
    expect(narrationVideo({ ...result(), revision: 3 })).toBeUndefined();
  });
  it("rejects foreign narration identity on status reads", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ ...result(), project_id: "foreign" }), { status: 200 }),
    );
    await expect(new ApiClient("", fetcher).getNarration("project", "narration", "synthetic"))
      .rejects.toThrow("identity mismatch");
  });
  it("routes source analysis separately from Wan with a bounded source ID", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify(result("queued")), { status: 202 }),
    );
    await new ApiClient("", fetcher).startNarration("project", "source",
      { analysis_mode: "manual", ocr: true, vision: false }, "request", "synthetic");
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/projects/project/narrations");
    expect(JSON.parse(String(fetcher.mock.calls[0]?.[1]?.body))).toEqual({
      media_id: "source", options: { analysis_mode: "manual", ocr: true, vision: false },
    });
  });
  it("submits a versioned training draft to the project-scoped endpoint", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify(result("awaiting_script_approval")), { status: 200 }),
    );
    const draft = { title: "Synthetic" };
    await new ApiClient("", fetcher).editTrainingDraft("project", "narration", 3, draft, "synthetic");
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/projects/project/narrations/narration/training-draft");
    expect(fetcher.mock.calls[0]?.[1]?.method).toBe("PUT");
    expect(JSON.parse(String(fetcher.mock.calls[0]?.[1]?.body)))
      .toEqual({ expected_revision: 3, draft });
  });
  it("shows source, evidence and approval controls without a generated preview", () => {
    const html = renderToStaticMarkup(<NarrationWorkspace projectId="project" token="synthetic"
      media={[]} onActivate={() => undefined} />);
    expect(html).toContain("Start narration analysis");
    expect(html).toContain("Manual script");
    expect(html).toContain("Vision and OCR are optional enhancements");
    expect(html).toContain("Extract on-screen text with private Docling RapidOCR");
    expect(html).not.toContain("Narrated source video");
    expect(html).not.toContain("Generate AI video");
  });
  it("defaults a new form to OCR on and GPU vision off", () => {
    const html = renderToStaticMarkup(<NarrationWorkspace projectId="project" token="synthetic"
      media={[]} onActivate={() => undefined} />);
    // OCR checkbox is rendered checked; vision checkbox is rendered unchecked.
    expect(html).toContain("OCR: <strong>on</strong>");
    expect(html).toContain("vision: <strong>off</strong>");
    expect(html).not.toContain("GPU vision is enabled");
  });
  it("states the selected workflow and processing modes before submission", () => {
    const html = renderToStaticMarkup(<NarrationWorkspace projectId="project" token="synthetic"
      media={[]} onActivate={() => undefined} />);
    expect(html).toContain("Selected workflow:");
    expect(html).toContain("analysis mode:");
    expect(html).toContain("Silent recording to training module");
  });
});

describe("narration timing panel", () => {
  it("warns when measured speech leaves undeclared silence", () => {
    const html = renderToStaticMarkup(<NarrationTimingPanel timing={{
      predicted_seconds: 28.125,
      timeline_seconds: 90.124,
      measured: {
        provider: "espeak_ng", voice: "en-us",
        audio_duration_seconds: 90.124, timeline_seconds: 90.124,
        coverage: {
          status: "timing_revision_required", reason: "unintended_silence",
          spoken_seconds: 35.31, silent_seconds: 54.814, timeline_seconds: 90.124,
          overall_coverage: 0.392, intentional_silence: false, findings: [],
        },
      },
    }} />);
    expect(html).toContain("28.1s");      // script estimate
    expect(html).toContain("1m 30.1s");   // video length
    expect(html).toContain("39% spoken");
    expect(html).toContain("54.8s of undeclared silence");
  });

  it("does not warn for a complete, fully spoken narration", () => {
    const html = renderToStaticMarkup(<NarrationTimingPanel timing={{
      predicted_seconds: 84, timeline_seconds: 90.124,
      measured: {
        provider: "kokoro", voice: "af_heart",
        audio_duration_seconds: 88.0, timeline_seconds: 90.124,
        coverage: {
          status: "complete", reason: "", spoken_seconds: 88, silent_seconds: 2.1,
          timeline_seconds: 90.124, overall_coverage: 0.977, intentional_silence: false,
          findings: [],
        },
      },
    }} />);
    expect(html).toContain("98% spoken");
    expect(html).not.toContain("undeclared silence");
  });

  it("says nothing when no render has been measured yet", () => {
    const html = renderToStaticMarkup(<NarrationTimingPanel timing={{
      predicted_seconds: 28.125, timeline_seconds: 90.124, measured: null,
    }} />);
    expect(html).toContain("not rendered yet");
  });

  it("renders nothing without timing data", () => {
    expect(renderToStaticMarkup(<NarrationTimingPanel timing={null} />)).toBe("");
  });
});
