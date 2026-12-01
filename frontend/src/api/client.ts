import type {
  AuthSession,
  CreateWanGenerationInput,
  CreateRenderInput,
  CreateProjectInput,
  LoginInput,
  MediaAsset,
  ModelList,
  Project,
  ProjectList,
  User,
  VideoJob,
  JobReview,
  ReviewDecision,
  NarrationResult,
  NarrationSegment,
  NarrationListing,
  NarrationSettings,
  SpeechCatalog,
  TrainingProcedureStep,
  TrainingAgentStatus,
  DeliverableList,
  MediaAccessTicket,
} from "./types";

// Production reaches the private API only through nginx on the page's origin.
// An explicit origin override is a development-only convenience.
const API_BASE_URL = import.meta.env.PROD
  ? ""
  : (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type UnauthorizedHandler = (token?: string) => void;

export class ApiClient {
  private unauthorizedHandler?: UnauthorizedHandler;

  constructor(
    private readonly baseUrl: string = API_BASE_URL,
    // Native browser fetch must not receive an ApiClient instance as `this`.
    private readonly fetcher: typeof fetch = (...args) => globalThis.fetch(...args),
  ) {}

  setUnauthorizedHandler(handler: UnauthorizedHandler): void {
    this.unauthorizedHandler = handler;
  }

  private async request<T>(
    path: string,
    options: RequestInit = {},
    token?: string,
    responseType: "json" | "blob" = "json",
  ): Promise<T> {
    const headers = new Headers(options.headers);
    const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
    if (options.body && !isFormData && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let response: Response;
    try {
      response = await this.fetcher(`${this.baseUrl}${path}`, {
        ...options,
        cache: "no-store",
        credentials: "omit",
        redirect: "error",
        headers,
      });
    } catch {
      throw new ApiError("Unable to reach the API. Check the API URL and connection.", 0);
    }

    if (!response.ok) {
      const errorMessage = await this.readError(response);
      if (response.status === 401) this.unauthorizedHandler?.(token);
      throw new ApiError(errorMessage, response.status);
    }
    if (response.status === 204) return undefined as T;
    if (responseType === "blob") return (await response.blob()) as T;
    return (await response.json()) as T;
  }

  private async readError(response: Response): Promise<string> {
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        const detail = body.detail;
        if (typeof detail === "string") return detail;
      }
    } catch {
      // Fall through to an HTTP status message for non-JSON responses.
    }
    return `Request failed (${response.status} ${response.statusText || "API error"}).`;
  }

  async login(credentials: LoginInput): Promise<AuthSession> {
    return this.request<AuthSession>("/v1/auth/session", {
      method: "POST",
      body: JSON.stringify(credentials),
    });
  }

  async register(credentials: LoginInput): Promise<User> {
    return this.request<User>("/v1/auth/register", {
      method: "POST", body: JSON.stringify(credentials),
    });
  }

  async logout(token: string): Promise<void> {
    await this.request<void>("/v1/auth/session", { method: "DELETE" }, token);
  }

  async currentUser(token: string): Promise<User> {
    return this.request<User>("/v1/auth/session", {}, token);
  }

  async listProjects(token: string): Promise<Project[]> {
    const result = await this.request<Project[] | ProjectList>("/v1/projects", {}, token);
    return Array.isArray(result) ? result : result.projects;
  }

  async createProject(input: CreateProjectInput, token: string): Promise<Project> {
    return this.request<Project>(
      "/v1/projects",
      { method: "POST", body: JSON.stringify(input) },
      token,
    );
  }

  async uploadMedia(projectId: string, file: File, token: string): Promise<MediaAsset> {
    const body = new FormData();
    body.append("file", file);
    return this.request<MediaAsset>(
      `/v1/projects/${encodeURIComponent(projectId)}/media`,
      { method: "POST", body },
      token,
    );
  }

  async listMedia(projectId: string, token: string): Promise<MediaAsset[]> {
    return this.request<MediaAsset[]>(
      `/v1/projects/${encodeURIComponent(projectId)}/media`, {}, token,
    );
  }

  async createRenderJob(
    projectId: string,
    input: CreateRenderInput,
    idempotencyKey: string,
    token: string,
  ): Promise<VideoJob> {
    return this.request<VideoJob>(
      `/v1/projects/${encodeURIComponent(projectId)}/jobs`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify(input),
      },
      token,
    );
  }

  async createWanGenerationJob(
    projectId: string,
    input: CreateWanGenerationInput,
    idempotencyKey: string,
    token: string,
  ): Promise<VideoJob> {
    return this.request<VideoJob>(
      "/v1/jobs",
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ ...input, project_id: projectId }),
      },
      token,
    );
  }

  async listModels(token: string): Promise<ModelList> {
    return this.request<ModelList>("/v1/models", {}, token);
  }

  async getJob(jobId: string, token: string): Promise<VideoJob> {
    return this.request<VideoJob>(`/v1/jobs/${encodeURIComponent(jobId)}`, {}, token);
  }

  async getReviews(jobId: string, token: string): Promise<JobReview[]> {
    return this.request<JobReview[]>(`/v1/jobs/${encodeURIComponent(jobId)}/reviews`, {}, token);
  }

  async reviewJob(jobId: string, input: ReviewDecision, token: string): Promise<VideoJob> {
    return this.request<VideoJob>(
      `/v1/jobs/${encodeURIComponent(jobId)}/review`,
      { method: "POST", body: JSON.stringify(input) },
      token,
    );
  }

  async getArtifact(jobId: string, token: string): Promise<Blob> {
    return this.request<Blob>(
      `/v1/jobs/${encodeURIComponent(jobId)}/artifact`,
      {},
      token,
      "blob",
    );
  }

  async getProjectArtifact(projectId: string, artifactId: string, token: string): Promise<Blob> {
    return this.request<Blob>(
      `/v1/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}`,
      {},
      token,
      "blob",
    );
  }

  async startNarration(projectId: string, mediaId: string, options: Record<string, unknown>,
    key: string, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations`, {
      method: "POST", headers: { "Idempotency-Key": key },
      body: JSON.stringify({ media_id: mediaId, options }),
    }, token);
  }

  async getNarration(projectId: string, id: string, token: string): Promise<NarrationResult> {
    const result = await this.request<NarrationResult>(
      `/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}`, {}, token);
    if (result.id !== id || result.project_id !== projectId) {
      throw new ApiError("Narration response identity mismatch.", 409);
    }
    return result;
  }

  async listNarrations(projectId: string, token: string): Promise<NarrationListing[]> {
    return this.request<NarrationListing[]>(
      `/v1/projects/${encodeURIComponent(projectId)}/narrations`, {}, token);
  }

  async editNarration(projectId: string, id: string, revision: number,
    segments: NarrationSegment[], token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/script`,
      { method: "PUT", body: JSON.stringify({ expected_revision: revision, segments }) }, token);
  }

  async reviewTrainingProcedure(projectId: string, id: string, revision: number,
    steps: TrainingProcedureStep[], comment: string, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/procedure-review`,
      { method: "POST", body: JSON.stringify({ expected_revision: revision, steps, comment }) }, token);
  }

  async generateTrainingDraft(projectId: string, id: string, revision: number, objectives: string,
    learnerLevel: string, feedback: string, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/training-draft`,
      { method: "POST", body: JSON.stringify({
        expected_revision: revision, objectives, learner_level: learnerLevel, feedback,
      }) }, token);
  }

  async editTrainingDraft(projectId: string, id: string, revision: number,
    draft: unknown, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/training-draft`,
      { method: "PUT", body: JSON.stringify({ expected_revision: revision, draft }) }, token);
  }

  async getTrainingAgentStatus(projectId: string, id: string, token: string): Promise<TrainingAgentStatus> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/training-agent`,
      {}, token);
  }

  async reopenTrainingProcedure(projectId: string, id: string, revision: number,
    token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/procedure-reopen`,
      { method: "POST", body: JSON.stringify({ expected_revision: revision }) }, token);
  }

  async approveNarration(projectId: string, id: string, revision: number,
    decision: "approved" | "rejected", token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/approval`,
      { method: "POST", body: JSON.stringify({ expected_revision: revision, decision }) }, token);
  }

  async renderNarration(projectId: string, id: string, revision: number,
    settings: NarrationSettings, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/render`,
      { method: "POST", body: JSON.stringify({ expected_revision: revision, ...settings }) }, token);
  }

  async retryNarration(projectId: string, id: string, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/retry`,
      { method: "POST" }, token);
  }

  // Resolved speech catalog. Only providers the server reports as "ready" may
  // be selected; the UI never invents a voice the worker cannot speak.
  async speechCatalog(token: string): Promise<SpeechCatalog> {
    return this.request("/v1/speech/voices", {}, token);
  }

  async previewNarrationVoice(projectId: string, id: string, revision: number,
    settings: NarrationSettings, token: string): Promise<NarrationResult> {
    return this.request(`/v1/projects/${encodeURIComponent(projectId)}/narrations/${encodeURIComponent(id)}/voice-preview`,
      { method: "POST", body: JSON.stringify({ expected_revision: revision, ...settings }) }, token);
  }

  async cancelJob(id: string, token: string): Promise<VideoJob> {
    return this.request(`/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }, token);
  }

  // --- Project deliverables ---------------------------------------------

  async listDeliverables(projectId: string, token: string,
    options: { limit?: number; offset?: number } = {}): Promise<DeliverableList> {
    const query = new URLSearchParams();
    if (options.limit !== undefined) query.set("limit", String(options.limit));
    if (options.offset !== undefined) query.set("offset", String(options.offset));
    const suffix = query.size ? `?${query}` : "";
    const result = await this.request<DeliverableList>(
      `/v1/projects/${encodeURIComponent(projectId)}/deliverables${suffix}`, {}, token);
    if (result.project_id !== projectId) {
      throw new ApiError("Deliverables response identity mismatch.", 409);
    }
    return result;
  }

  /**
   * Mint a short-lived ticket a native <video>/<track> element can use.
   * The session bearer itself is never placed in a URL or in storage.
   */
  async createMediaTicket(projectId: string, jobId: string, artifactId: string,
    token: string): Promise<MediaAccessTicket> {
    return this.request<MediaAccessTicket>(
      `/v1/projects/${encodeURIComponent(projectId)}/deliverables/`
      + `${encodeURIComponent(jobId)}/access-ticket/${encodeURIComponent(artifactId)}`,
      { method: "POST" }, token);
  }

  /** Authenticated artifact download. Returns the bytes and the server filename. */
  async downloadDeliverable(projectId: string, jobId: string, artifactId: string,
    token: string): Promise<{ blob: Blob; filename: string }> {
    return this.download(
      `/v1/projects/${encodeURIComponent(projectId)}/deliverables/`
      + `${encodeURIComponent(jobId)}/artifacts/${encodeURIComponent(artifactId)}`,
      token,
    );
  }

  /** Authenticated ZIP package of one approved deliverable. */
  async downloadDeliverablePackage(projectId: string, jobId: string,
    token: string): Promise<{ blob: Blob; filename: string }> {
    return this.download(
      `/v1/projects/${encodeURIComponent(projectId)}/deliverables/`
      + `${encodeURIComponent(jobId)}/package`,
      token,
    );
  }

  private async download(path: string, token: string): Promise<{ blob: Blob; filename: string }> {
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response: Response;
    try {
      response = await this.fetcher(`${this.baseUrl}${path}`, {
        cache: "no-store", credentials: "omit", redirect: "error", headers,
      });
    } catch {
      throw new ApiError("Unable to reach the API. Check the API URL and connection.", 0);
    }
    if (!response.ok) {
      const errorMessage = await this.readError(response);
      if (response.status === 401) this.unauthorizedHandler?.(token);
      throw new ApiError(errorMessage, response.status);
    }
    return {
      blob: await response.blob(),
      filename: filenameFromDisposition(response.headers.get("Content-Disposition")),
    };
  }
}

/** The server's ASCII Content-Disposition name, never a client-chosen path. */
function filenameFromDisposition(value: string | null): string {
  const match = value ? /filename="([^"]*)"/i.exec(value) : null;
  // Strip any directory component first: a server-supplied name is data, never a
  // path, and a browser must not be handed something like "../../evil.zip".
  const leaf = (match?.[1] ?? "").replace(/\\/g, "/").split("/").pop() ?? "";
  const candidate = leaf.replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^\.+/, "");
  return candidate ? candidate : "download";
}

export const api = new ApiClient();
