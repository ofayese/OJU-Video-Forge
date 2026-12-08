import type { MediaAsset, VideoJob } from "../../api/types";

/**
 * Human-readable description of a job's operation and output. Deliberately
 * explicit: an AI generation is never described as narration, and a preview is
 * never described as verified.
 */
export function JobOutputDescription({ job, media }: { job: VideoJob; media: MediaAsset[] }) {
  const source = media.find((asset) => asset.id === job.media_id);
  const isNarration = job.operation === "narrate_existing_video";
  const output = job.operation === "wan22_t2v" ? "AI-generated video (not narration)"
    : job.operation === "render_timeline_v1" ? "Timeline-rendered video"
      : job.operation === "render_test" ? "Synthetic test video"
        : isNarration ? "Narrated source video"
          : "No verified narrated video";
  const videoOperation = ["wan22_t2v", "render_timeline_v1", "render_test", "narrate_existing_video"].includes(job.operation ?? "");
  return <>
    <p>Operation: {job.operation ?? "unknown"} · Output: {output}</p>
    <p>Source video: {source?.filename ?? (job.media_id ? job.media_id
      : job.operation === "render_timeline_v1" ? "Selected timeline clips" : "None")}</p>
    {isNarration && job.project_artifact_id && job.review_artifact && <>
      <p>Artifact ID: {job.project_artifact_id}</p>
      <p>Artifact SHA-256: {job.review_artifact.sha256}</p>
    </>}
    {job.status === "awaiting_review" && videoOperation &&
      <p role="status">{output} complete; awaiting review. This does not verify narration.</p>}
    {isNarration && job.status === "approved" &&
      <p role="status">Narrated video rendered and approved. Artifact preserved for review.</p>}
  </>;
}
