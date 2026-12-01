import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ApiClient } from "../api/client";
import type { NarrationResult, SpeechCatalog } from "../api/types";
import { NarrationTimingPanel, NarrationWorkspace, SpeechVoiceSelector, narrationVideo, safeHref } from "./NarrationWorkspace";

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

describe("speech voice selector", () => {
  function catalog(overrides: Partial<SpeechCatalog> = {}): SpeechCatalog {
    return {
      schema_version: 1,
      providers: [
        {
          id: "kokoro", label: "Kokoro-82M (local neural)", description: "local", kind: "local",
          model: "hexgrad/Kokoro-82M", model_revision: "f3ff3571791e39611d31c381e3a41a3af07b4987",
          license: "Apache-2.0", status: "ready", reason: "", audio_sample_rate: 22050,
          voices: [
            { id: "af_heart", label: "Kokoro af_heart", accent: "en-US", gender: "female", grade: "A", traits: [], presets: [] },
            { id: "bf_emma", label: "Kokoro bf_emma", accent: "en-GB", gender: "female", grade: "B-", traits: [], presets: [] },
          ],
          supports_rate: true, rate_range: [100, 220], supports_expressiveness: false,
          expressiveness_label: "", requires_consent_for_egress: false, admission: "none",
        },
        {
          id: "chatterbox", label: "Chatterbox (local neural, GPU)", description: "", kind: "local",
          model: "resemble-ai/chatterbox", model_revision: "", license: "MIT",
          status: "unavailable", reason: "tts_chatterbox_runtime_missing", audio_sample_rate: 22050,
          voices: [], supports_rate: true, rate_range: [100, 220], supports_expressiveness: true,
          expressiveness_label: "Exaggeration", requires_consent_for_egress: false, admission: "gpu",
        },
        {
          id: "espeak_ng", label: "eSpeak NG (legacy, basic quality)", description: "", kind: "local",
          model: "espeak-ng", model_revision: "1.51", license: "GPL-3.0-or-later",
          status: "ready", reason: "", audio_sample_rate: 22050,
          voices: [
            { id: "en-us", label: "English (US) - eSpeak NG", accent: "en-US", gender: "unknown", grade: "basic", traits: [], presets: [] },
          ],
          supports_rate: true, rate_range: [100, 220], supports_expressiveness: false,
          expressiveness_label: "", requires_consent_for_egress: false, admission: "none",
        },
      ],
      presets: [], default_provider: "kokoro", default_voice: "af_heart",
      legacy_provider: "espeak_ng", warnings: ["chatterbox: tts_chatterbox_runtime_missing"],
      catalog_sha256: "0".repeat(64),
      ...overrides,
    };
  }

  it("offers only ready providers and shows the selected provider's voices", () => {
    const html = renderToStaticMarkup(<SpeechVoiceSelector catalog={catalog()}
      settings={{ voice: "en-us", rate: 160, audio_mode: "replace", original_volume: 20,
        narration_gain: 100, render_annotations: false, render_profile: "source_passthrough",
        tts_provider: "kokoro", tts_voice: "af_heart" }}
      onChange={() => undefined} />);
    expect(html).toContain("Kokoro-82M (local neural)");
    expect(html).toContain("eSpeak NG (legacy, basic quality)");
    expect(html).not.toContain("Chatterbox (local neural, GPU)");
    expect(html).toContain("Kokoro af_heart");
    expect(html).toContain("Kokoro bf_emma");
    expect(html).toContain("Apache-2.0");
    expect(html).toContain("chatterbox: tts_chatterbox_runtime_missing");
  });

  it("falls back to the legacy espeak voices when no catalog is loaded", () => {
    const html = renderToStaticMarkup(<SpeechVoiceSelector catalog={null}
      settings={{ voice: "en-gb", rate: 160, audio_mode: "replace", original_volume: 20,
        narration_gain: 100, render_annotations: false, render_profile: "source_passthrough" }}
      onChange={() => undefined} />);
    expect(html).toContain("English US");
    expect(html).toContain("English UK");
  });
});
