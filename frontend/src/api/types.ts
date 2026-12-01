export interface User {
  id: string;
  username: string;
  roles?: string[];
  provider?: string;
}

export interface AuthSession {
  access_token: string;
  token_type?: string;
  user?: User;
}

export interface Project {
  id: string;
  name: string;
  created_at?: string;
}

export interface ProjectList {
  projects: Project[];
}

export interface CreateProjectInput {
  name: string;
}

export interface MediaAsset {
  id: string;
  project_id: string;
  filename: string;
  size_bytes: number;
  content_type: string;
  sha256: string;
}

export interface TimelineClip {
  media_id: string;
  in_ms: number;
  out_ms: number;
}

export interface TimelineV1 {
  version: 1;
  clips: TimelineClip[];
  output: { profile: "preview"; format: "mp4" };
  title?: TimelineOverlay;
  captions?: TimelineOverlay[];
  audio?: { media_id: string; in_ms: number; volume_percent: number };
}

export interface TimelineOverlay {
  text: string;
  start_ms: number;
  end_ms: number;
}

export interface CreateRenderInput {
  operation: "render_timeline_v1";
  timeline: TimelineV1;
}

export interface CreateWanGenerationInput {
  operation: "wan22_t2v";
  prompt: string;
  negative_prompt: string;
  width: number;
  height: number;
  frames: number;
  fps: number;
  seed: number;
}

export interface VideoJob {
  id: string;
  operation?: string;
  project_id?: string | null;
  media_id?: string | null;
  status: string;
  artifact: string | null;
  project_artifact_id?: string | null;
  error: string | null;
  dispatch_attempts?: number;
  dispatch_error?: string | null;
  review_contract_version: number;
  review_version: number;
  review_enabled: boolean;
  can_review: boolean;
  review_artifact: ArtifactIdentity | null;
}

export interface ArtifactIdentity {
  id: string;
  sha256: string;
}

export interface ReviewDecision {
  decision: "approved" | "rejected";
  expected_version: number;
  expected_artifact: ArtifactIdentity;
}

export interface JobReview {
  contract_version: number;
  job_id: string;
  actor: string;
  at: string;
  artifact_id: string;
  artifact_sha256: string;
  expected_version: number;
  version: number;
  decision: "approved" | "rejected";
}

export interface VideoModel {
  id: string;
  operation: string;
  status: string;
}

export interface ModelList {
  models: VideoModel[];
}

export interface LoginInput {
  username: string;
  password: string;
}

export interface NarrationSegment {
  id: string;
  start_ms: number;
  end_ms: number;
  text: string;
  evidence: string[];
  uncertainty: string;
  estimated_ms: number;
}

export interface TrainingProcedureStep {
  id: string;
  step_type: "linear" | "decision" | "branch" | "join";
  start_ms: number;
  end_ms: number;
  description: string;
  evidence: string[];
  uncertainty: ("click" | "keyboard" | "intent" | "visual")[];
  evidence_category: "direct_observation" | "supported_inference" | "unverified" | "missing";
  confidence: "unassessed" | "low" | "medium" | "high";
  decision: "pending" | "accepted" | "rejected";
  condition?: string;
  branch_targets?: string[];
  default_target?: string;
  parent_decision?: string;
}

export interface TrainingClaim {
  text: string;
  kind: "evidence" | "supplemental";
  evidence: string[];
}

export interface TrainingDraft {
  title: string;
  audience: string;
  prerequisites: TrainingClaim[];
  learning_objectives: TrainingClaim[];
  chapters: (TrainingClaim & { id: string; start_ms: number; end_ms: number })[];
  script: (TrainingClaim & { id: string; start_ms: number; end_ms: number })[];
  annotations: (TrainingClaim & { id: string; start_ms: number; end_ms: number })[];
  technical_explanations: TrainingClaim[];
  lab_steps: TrainingClaim[];
  validation_checkpoints: TrainingClaim[];
  troubleshooting: TrainingClaim[];
  assessment: TrainingClaim[];
  answer_explanations: TrainingClaim[];
}

export interface TrainingStageDiagnostic {
  stage: string;
  schema_version?: number;
  model_identifier?: string;
  model_digest?: string;
  endpoint_sha256?: string;
  ollama_version?: string;
  api_route?: string;
  context_tokens?: number;
  output_token_limit?: number;
  stage_timeout_seconds?: number;
  thinking_requested?: boolean;
  thinking_present?: boolean;
  thinking_control_reported?: boolean;
  thinking_disable_supported?: boolean | null;
  thinking_default?: boolean | string | null;
  thinking_behavior?: string;
  completion_reason?: string | null;
  prompt_tokens?: number | null;
  generated_tokens?: number | null;
  response_length_chars?: number | null;
  inference_duration_ms?: number | null;
  http_status?: number;
  schema_validation_result?: string;
  evidence_validation_result?: string;
  ollama_model_memory?: {
    status: string;
    model_bytes: number | null;
    gpu_bytes: number | null;
  };
  worker_container_memory_bytes?: number | null;
}

export interface TrainingProvenance {
  schema_version: 1 | 2;
  source_video_sha256: string;
  source_revision: number;
  approved_procedure_revision: number;
  provider: { provider: string; model: string; model_digest: string; endpoint_sha256: string };
  review_status: "pending_human_review" | "human_approved";
  stages: TrainingStageDiagnostic[];
  elements: {
    path: string;
    content_sha256: string;
    element_sha256?: string;
    parent_content_sha256?: string;
    parent_element_sha256?: string;
    source_video_sha256: string;
    evidence_ids: string[];
    source_timestamps_ms: { evidence_id: string; timestamp_ms: number }[];
    approved_procedure_revision: number;
    provider: { provider: string; model: string; model_digest: string; endpoint_sha256: string };
    generation_stage: string;
    schema_version: 1 | 2;
    review_status: string;
  }[];
}

export interface TrainingAgentStatus {
  status: "disabled" | "unconfigured" | "unavailable" | "degraded" | "ready";
  reason: string;
  provider: { provider: string; model: string; model_digest: string; endpoint_sha256: string } | null;
}

export interface NarrationSettings {
  voice: "en-us" | "en-gb";
  rate: number;
  audio_mode: "replace" | "mix" | "preserve";
  original_volume: number;
  narration_gain: number;
  render_annotations: boolean;
  render_profile: "source_passthrough" | "h264_aac";
  // Engine selection. Defaults reproduce the previous espeak-ng behaviour, so a
  // request without these fields is still valid; a neural voice is named here.
  tts_provider?: string;
  tts_voice?: string;
  tts_expressiveness?: number | null;
  intentional_silence?: boolean;
}

// Mirrors app/speech_providers.py. ``status`` is resolved on the server: an
// "unavailable" provider is shown with its reason, never offered as selectable.
export interface SpeechVoice {
  id: string;
  label: string;
  accent: string;
  gender: "female" | "male" | "unknown";
  grade: string;
  traits: string[];
  presets: string[];
}

export interface SpeechProvider {
  id: string;
  label: string;
  description: string;
  kind: "local" | "hosted";
  model: string;
  model_revision: string;
  license: string;
  status: "ready" | "unavailable" | "disabled";
  reason: string;
  audio_sample_rate: number;
  voices: SpeechVoice[];
  supports_rate: boolean;
  rate_range: number[];
  supports_expressiveness: boolean;
  expressiveness_label: string;
  requires_consent_for_egress: boolean;
  admission: "none" | "lease" | "gpu";
}

export interface SpeechCatalog {
  schema_version: number;
  providers: SpeechProvider[];
  presets: Record<string, unknown>[];
  default_provider: string;
  default_voice: string;
  legacy_provider: string;
  warnings: string[];
  catalog_sha256: string;
}

export interface NarrationOcrProvenance {
  provider: string;
  provider_version: string;
  engine: string;
  engine_version: string;
  runtime: string;
  model_sha256: Record<string, string>;
}

export interface NarrationListing {
  id: string;
  media_id: string | null;
  media_filename: string | null;
  job_id: string | null;
  stage: string;
  error: string | null;
  revision: number;
  approved_revision: number | null;
  workflow: string;
  render_profile: string;
  has_approved_script: boolean;
}

export interface NarrationResult {
  id: string;
  project_id: string;
  media_id: string;
  job_id: string;
  stage: string;
  error: string | null;
  revision: number;
  approved_revision: number | null;
  script: NarrationSegment[];
  options: Record<string, unknown>;
  analysis: {
    procedure?: { contract_version: number; status: string; steps: TrainingProcedureStep[] };
    training_module?: {
      contract_version: number;
      schema_version?: number;
      draft: TrainingDraft;
      provider: { provider: string; model: string; model_digest: string };
      provenance?: TrainingProvenance;
    };
    training_generation_diagnostics?: { schema_version: number; stages: TrainingStageDiagnostic[] };
    media?: { format: { duration: string } };
    transcript?: { status: string; language?: string | null };
    scene_analysis?: { status: string; error: string | null };
    ocr?: string;
    vision?: string;
    scenes?: { id: string; timestamp_ms: number; major_change: boolean; ocr: string | null;
      artifact_id?: string; frame_sha256?: string;
      ocr_provenance?: NarrationOcrProvenance | null;
      ocr_status?: string; ocr_error?: string | null;
      vision: { text: string; uncertain: boolean } | null;
      vision_status?: string; vision_error?: string | null }[];
  };
  artifacts: { id: string; job_id: string; filename: string; media_type: string;
    sha256: string; size_bytes: number; script_revision: number }[];
  /** Predicted vs measured narration duration; a mismatch must be reconciled. */
  timing?: NarrationTiming | null;
}

export interface NarrationTiming {
  predicted_seconds: number;
  timeline_seconds: number | null;
  measured: {
    provider: string | null;
    voice: string | null;
    audio_duration_seconds: number | null;
    timeline_seconds: number | null;
    coverage: NarrationCoverage | null;
  } | null;
}

/** Verdict of the measured timing contract (app/narration.py narration_coverage). */
export interface NarrationCoverage {
  status: "complete" | "timing_revision_required" | "needs_script_revision";
  reason: string;
  spoken_seconds: number;
  silent_seconds: number;
  timeline_seconds: number;
  overall_coverage: number;
  intentional_silence: boolean;
  findings: { segment_id?: string; reason: string }[];
}

// ---------------------------------------------------------------------------
// Project deliverables (GET /v1/projects/{id}/deliverables)
// ---------------------------------------------------------------------------

/** Delivery readiness, distinct from the workflow status it is derived from. */
export type DeliveryState =
  | "approved"
  | "awaiting_review"
  | "processing"
  | "rejected"
  | "failed"
  | "missing_artifact";

export type ArtifactKind = "video" | "audio" | "subtitles" | "provenance" | "other";

export interface DeliverableArtifact {
  id: string;
  filename: string;
  media_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string | null;
  is_primary: boolean;
  kind: ArtifactKind;
  downloadable: boolean;
  previewable: boolean;
}

export interface DeliverableNarrationFacts {
  provider: string | null;
  voice: string | null;
  model: string | null;
  model_revision: string | null;
  render_profile: string | null;
  stage: string | null;
  revision: number | null;
  approved_revision: number | null;
  /** Measured length of the synthesized speech, from the job's provenance. */
  audio_duration_seconds: number | null;
  timeline_seconds: number | null;
  is_legacy_engine: boolean | null;
}

export interface DeliverableSourceMedia {
  id: string;
  filename: string;
  sha256: string;
  size_bytes: number;
}

export interface DeliverableReview {
  decision: "approved" | "rejected";
  actor: string;
  at: string | null;
  version: number;
  artifact_id: string;
  artifact_sha256: string;
}

export interface DeliverableMediaFacts {
  duration_seconds: number;
  width: number | null;
  height: number | null;
  video_codec: string | null;
}

export interface Deliverable {
  job_id: string;
  project_id: string;
  operation: string;
  product_name: string;
  output_type: "video" | "audio" | "other";
  /** Human-facing product type (timeline render, narrated video, ...). */
  product_type: string;
  /** True only when the product carries a registered narration audio track. */
  has_narration: boolean;
  audio_present: boolean;
  audio_duration_seconds: number | null;
  timeline_seconds: number | null;
  is_legacy_engine: boolean | null;
  created_at: string | null;
  updated_at: string | null;
  source_media: DeliverableSourceMedia | null;
  narration_id: string | null;
  narration: DeliverableNarrationFacts | null;
  render_profile: string | null;
  workflow_status: string;
  delivery_state: DeliveryState;
  delivery_ready: boolean;
  review_accessible: boolean;
  quarantined: boolean;
  review_version: number;
  review: DeliverableReview | null;
  provenance: {
    tts: Record<string, unknown> | null;
    render_profile: string | null;
    render_codec: string | null;
    output_sha256: string | null;
    script_revision: number | null;
  } | null;
  artifacts: DeliverableArtifact[];
  media: DeliverableMediaFacts | null;
  can_download: boolean;
  can_package: boolean;
  review_access: boolean;
}

export interface DeliverableList {
  project_id: string;
  role: string;
  deliverables: Deliverable[];
  total: number;
  limit: number;
  offset: number;
  /** Jobs withheld from the listing by the incident-exclusion safeguard. */
  excluded_count: number;
}

export interface MediaAccessTicket {
  ticket: string;
  expires_at: string;
  expires_in: number;
  url: string;
  artifact_id: string;
  sha256: string;
  media_type: string;
  access: "approved_delivery" | "review_access";
}
