import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ApiError } from "../api/client";
import type { Deliverable, DeliverableList } from "../api/types";
import {
  DeliverablesView,
  audioLabel,
  formatBytes,
  formatDate,
  formatDuration,
  isAuthorizationFailure,
} from "./ProjectDeliverables";

const ARTIFACTS: Deliverable["artifacts"] = [
  { id: "art-video", filename: "video.mp4", media_type: "video/mp4", size_bytes: 5_242_880,
    sha256: "a".repeat(64), created_at: null, is_primary: true, kind: "video",
    downloadable: true, previewable: true },
  { id: "art-wav", filename: "narration.wav", media_type: "audio/wav", size_bytes: 2_097_152,
    sha256: "b".repeat(64), created_at: null, is_primary: false, kind: "audio",
    downloadable: true, previewable: false },
  { id: "art-srt", filename: "narration.srt", media_type: "application/x-subrip",
    size_bytes: 1024, sha256: "c".repeat(64), created_at: null, is_primary: false,
    kind: "subtitles", downloadable: true, previewable: false },
  { id: "art-vtt", filename: "narration.vtt", media_type: "text/vtt", size_bytes: 1024,
    sha256: "d".repeat(64), created_at: null, is_primary: false, kind: "subtitles",
    downloadable: true, previewable: false },
  { id: "art-prov", filename: "provenance.json", media_type: "application/json",
    size_bytes: 512, sha256: "e".repeat(64), created_at: null, is_primary: false,
    kind: "provenance", downloadable: true, previewable: false },
];

function deliverable(overrides: Partial<Deliverable> = {}): Deliverable {
  return {
    job_id: "job-1",
    project_id: "project-1",
    operation: "narrate_existing_video",
    product_name: "reset-app-registration (narrated)",
    output_type: "video",
    product_type: "Narrated instructional video",
    has_narration: true,
    audio_present: true,
    audio_duration_seconds: 84.5,
    timeline_seconds: 90.12,
    is_legacy_engine: false,
    created_at: "2026-11-20T10:00:00Z",
    updated_at: "2026-11-20T10:05:00Z",
    source_media: {
      id: "media-1", filename: "reset-app-registration.mp4", sha256: "f".repeat(64),
      size_bytes: 1_000_000,
    },
    narration_id: "narration-1",
    narration: {
      provider: "espeak_ng", voice: "en-us", model: "espeak-ng", model_revision: "1.52",
      render_profile: "source_passthrough", stage: "awaiting_review", revision: 2,
      approved_revision: 2, audio_duration_seconds: 84.5, timeline_seconds: 90.12,
      is_legacy_engine: false,
    },
    render_profile: "source_passthrough",
    workflow_status: "approved",
    delivery_state: "approved",
    delivery_ready: true,
    review_accessible: true,
    quarantined: false,
    review_version: 3,
    review: {
      decision: "approved", actor: "reviewer", at: "2026-11-20T10:04:00Z", version: 3,
      artifact_id: "art-video", artifact_sha256: "a".repeat(64),
    },
    provenance: {
      tts: null, render_profile: "source_passthrough", render_codec: "mpeg4",
      output_sha256: "a".repeat(64), script_revision: 2,
    },
    artifacts: ARTIFACTS,
    media: { duration_seconds: 84.5, width: 1280, height: 720, video_codec: "mpeg4" },
    can_download: true,
    can_package: true,
    review_access: false,
    ...overrides,
  };
}

const noop = () => undefined;

function view(overrides: Partial<Parameters<typeof DeliverablesView>[0]> = {}): string {
  const items = overrides.data?.deliverables ?? [];
  return renderToStaticMarkup(<DeliverablesView
    data={null}
    busy={false}
    error=""
    actionError=""
    action=""
    approvedCount={items.filter((item) => item.delivery_ready).length}
    visible={items.filter((item) => item.delivery_ready)}
    historyOpen={false}
    detailFor=""
    previewJobId=""
    preview={null}
    onToggleHistory={noop}
    onToggleDetail={noop}
    onPreview={noop}
    onClosePreview={noop}
    onDownload={noop}
    onPackage={noop}
    {...overrides}
  />);
}

function listing(items: Deliverable[], overrides: Partial<DeliverableList> = {}): DeliverableList {
  return {
    project_id: "project-1", role: "owner", deliverables: items, total: items.length,
    limit: 100, offset: 0, excluded_count: 0, ...overrides,
  };
}

describe("Project Deliverables formatting", () => {
  it("formats sizes, durations and dates without inventing values", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(5_242_880)).toBe("5.0 MB");
    expect(formatBytes(-1)).toBe("—");
    expect(formatDuration(84.5)).toBe("1:25");
    expect(formatDuration(0)).toBe("—");
    expect(formatDuration(null)).toBe("—");
    expect(formatDate("2026-11-20T10:00:00Z")).toBe("2026-11-20 10:00:00 UTC");
    expect(formatDate(null)).toBe("—");
    expect(formatDate("not-a-date")).toBe("—");
  });

  it("treats 401/403/404 as authorization failures and not 409", () => {
    expect(isAuthorizationFailure(new ApiError("x", 401))).toBe(true);
    expect(isAuthorizationFailure(new ApiError("x", 403))).toBe(true);
    expect(isAuthorizationFailure(new ApiError("x", 404))).toBe(true);
    expect(isAuthorizationFailure(new ApiError("x", 409))).toBe(false);
    expect(isAuthorizationFailure(new Error("x"))).toBe(false);
  });
});

describe("Project Deliverables section", () => {
  it("labels the section and states that no Docker or CLI is needed", () => {
    const html = view({ data: listing([]) });
    expect(html).toContain("Project Deliverables");
    expect(html).toContain("no Docker, command line, or");
  });

  it("shows a loading state before data arrives", () => {
    const html = view({ data: null, busy: true });
    expect(html).toContain("Loading deliverables");
    expect(html).toContain('role="status"');
  });

  it("shows an empty state when the project has no outputs", () => {
    const html = view({ data: listing([]) });
    expect(html).toContain("No completed outputs yet");
    expect(html).not.toContain("Download MP4");
  });

  it("shows an explicit failure state instead of an empty list", () => {
    const html = view({ data: null, error: "Unable to reach the API." });
    expect(html).toContain('role="alert"');
    expect(html).toContain("Unable to reach the API.");
    expect(html).not.toContain("No completed outputs yet");
  });

  it("shows an unauthorized state when the project is not accessible", () => {
    const html = view({ data: null, error: "Project not found" });
    expect(html).toContain("Project not found");
    // A non-member must not be told the project exists but is empty.
    expect(html).not.toContain("No completed outputs yet");
  });

  it("offers preview, individual downloads and a package for an approved video", () => {
    const item = deliverable();
    const html = view({ data: listing([item]), approvedCount: 1, detailFor: "job-1" });
    expect(html).toContain("reset-app-registration (narrated)");
    expect(html).toContain("Approved deliverable");
    expect(html).toContain("Preview video");
    expect(html).toContain("Download MP4");
    expect(html).toContain("Download narration.wav");
    expect(html).toContain("Download SRT");
    expect(html).toContain("Download VTT");
    expect(html).toContain("Download complete package (ZIP)");
    // Provenance is listed in details, not offered as a product download button.
    expect(html).not.toContain("Download provenance.json");
  });

  it("shows product facts: creation date, duration, resolution, profile and size", () => {
    const html = view({ data: listing([deliverable()]) });
    expect(html).toContain("2026-11-20 10:00:00 UTC");
    expect(html).toContain("1:25");
    expect(html).toContain("1280 × 720");
    expect(html).toContain("source_passthrough");
    expect(html).toContain("5.0 MB");
    expect(html).toContain("reset-app-registration.mp4");
  });

  it("distinguishes a narrated video from a silent timeline render", () => {
    const narrated = deliverable();
    const timeline = deliverable({
      job_id: "job-timeline", operation: "render_timeline_v1",
      product_name: "reset-app-registration (render_timeline_v1)",
      product_type: "Timeline render",
      narration_id: null, narration: null, has_narration: false, audio_present: false,
      audio_duration_seconds: null, timeline_seconds: null,
      artifacts: ARTIFACTS.filter((artifact) => artifact.kind !== "audio"
        && artifact.kind !== "subtitles"),
    });
    const items = [narrated, timeline];
    const html = view({ data: listing(items), visible: items });
    expect(html).toContain("Narrated instructional video");
    expect(html).toContain("Narration audio (1:25)");
    expect(html).toContain("Timeline render");
    // A silent output must not claim a narration track it does not have.
    expect(html).toContain("No audio track");
  });

  it("reports measured narration length only when it is known", () => {
    expect(audioLabel(deliverable())).toBe("Narration audio (1:25)");
    expect(audioLabel(deliverable({ audio_duration_seconds: null })))
      .toBe("Narration audio");
    expect(audioLabel(deliverable({ has_narration: false, audio_present: false })))
      .toBe("No audio track");
  });

  it("does not advertise a package or final label for an unapproved output", () => {
    const pending = deliverable({
      delivery_state: "awaiting_review", delivery_ready: false, can_package: false,
      review_access: true, workflow_status: "awaiting_review",
    });
    const html = view({ data: listing([pending]), visible: [pending] });
    expect(html).toContain("Awaiting human review");
    expect(html).not.toContain("Download complete package");
    expect(html).not.toContain("Approved deliverable");
    expect(html).toContain("Review access only");
  });

  it("says nothing is approved when only pending outputs exist", () => {
    const pending = deliverable({ delivery_ready: false, can_package: false });
    const html = view({ data: listing([pending]), visible: [] });
    expect(html).toContain("Nothing is approved yet");
    expect(html).toContain("Show all outputs and history (1)");
  });

  it("explains a processing output rather than offering a download", () => {
    const running = deliverable({
      delivery_state: "processing", delivery_ready: false, can_package: false,
      review_accessible: false, review_access: false, workflow_status: "running",
    });
    const html = view({ data: listing([running]), visible: [running] });
    expect(html).toContain("Still processing");
    expect(html).toContain("still being generated");
    expect(html).not.toContain("Preview video");
  });

  it("lists multiple output jobs without losing their identity", () => {
    const first = deliverable();
    const second = deliverable({ job_id: "job-2", narration_id: "narration-2",
      product_name: "other-clip (narrated)" });
    const items = [first, second];
    const collapsed = view({ data: listing(items), approvedCount: 2 });
    expect(collapsed).toContain("reset-app-registration (narrated)");
    expect(collapsed).toContain("other-clip (narrated)");
    // Job identity appears in the details pane for the selected output only.
    expect(collapsed).not.toContain("job-2");
    const expanded = view({ data: listing(items), approvedCount: 2, detailFor: "job-2" });
    expect(expanded).toContain("job-2");
    expect(expanded).toContain("narration-2");
  });

  it("reports withheld incident records without exposing them", () => {
    const html = view({ data: listing([deliverable()], { excluded_count: 1 }) });
    expect(html).toContain("incident-exclusion safeguard");
    expect(html).toContain("1 record(s)");
  });

  it("renders a video element with a subtitle track only when a preview is open", () => {
    const closed = view({ data: listing([deliverable()]) });
    expect(closed).not.toContain("<video");
    const open = view({
      data: listing([deliverable()]),
      previewJobId: "job-1",
      preview: { jobId: "job-1", src: "/v1/projects/p/deliverables/j/preview/a?ticket=t",
        track: "/v1/projects/p/deliverables/j/preview/c?kind=subtitles&ticket=t" },
    });
    expect(open).toContain("<video");
    expect(open).toContain('controls=""');
    expect(open).toContain('preload="metadata"');
    expect(open).toContain("<track");
    expect(open).toContain("ticket=t");
    expect(open).toContain("Close preview");
  });

  it("shows artifact details with hashes and generation info on demand", () => {
    const closed = view({ data: listing([deliverable()]) });
    expect(closed).not.toContain("Speech provider");
    const open = view({
      data: listing([deliverable()]), approvedCount: 1, detailFor: "job-1",
    });
    expect(open).toContain("Speech provider");
    expect(open).toContain("espeak_ng");
    expect(open).toContain("approved by reviewer");
    expect(open).toContain("narration-1");
    expect(open).toContain("provenance.json");
    expect(open).toContain("aaaaaaaaaaaa"); // the primary artifact's short SHA-256
  });

  it("surfaces a failed download action without losing the listing", () => {
    const html = view({
      data: listing([deliverable()]), actionError: "Artifact integrity check failed",
    });
    expect(html).toContain("Artifact integrity check failed");
    expect(html).toContain("Download MP4");
  });

  it("marks the specific action that is in flight", () => {
    const html = view({ data: listing([deliverable()]), action: "package:job-1" });
    expect(html).toContain("Building package");
    expect(html).toContain("disabled=\"\"");
  });
});
