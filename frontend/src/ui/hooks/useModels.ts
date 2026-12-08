import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { VideoModel } from "../../api/types";

export interface ModelAvailability {
  /** The Wan 2.2 text-to-video model as reported by the API, if present. */
  model: VideoModel | undefined;
  ready: boolean;
  /** Operator-facing reason, derived from the API status - never invented. */
  availabilityNote: string;
  loading: boolean;
  error: unknown;
}

const FRIENDLY_STATUS: Record<string, string> = {
  configured: "Ready on this backend",
  checking: "Checking configuration",
  unconfigured: "Not configured for this backend",
  unavailable: "Unavailable on this backend",
  disabled: "Disabled on this backend",
  requires_local_gpu_profile_and_approved_workflow: "Requires a local GPU profile and an approved workflow",
  requires_local_gpu: "Requires the local GPU profile",
};

export function friendlyModelStatus(status: string): string {
  return FRIENDLY_STATUS[status] ?? status.replaceAll("_", " ");
}

/**
 * Resolves the generation model once per session. The API is the only source of
 * availability: a missing model, an unreachable API and an unconfigured model
 * are each shown as such, never assumed ready.
 */
export function useModels(token: string): ModelAvailability {
  const [models, setModels] = useState<VideoModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    void api.listModels(token).then((result) => {
      if (!active) return;
      setModels(result.models);
      setError(null);
    }).catch((reason: unknown) => {
      if (!active) return;
      setModels([]);
      setError(reason);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  return useMemo(() => {
    const model = models.find((item) => item.operation === "wan22_t2v");
    return {
      model,
      ready: model?.status === "configured",
      availabilityNote: model ? friendlyModelStatus(model.status) : "No generation model reported by this backend",
      loading,
      error,
    };
  }, [models, loading, error]);
}
