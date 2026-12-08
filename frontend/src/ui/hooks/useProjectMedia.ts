import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import type { MediaAsset } from "../../api/types";
import { errorDetails } from "../components";

/**
 * Project media, shared by every workspace in the desktop shell.
 *
 * The list is loaded once per project and kept in memory while the user moves
 * between workspaces, so switching from the Media Library to the Timeline does
 * not reload or lose the selected asset. Uploads stay sequential: the API
 * client is the only writer and a second concurrent upload is rejected locally.
 */
export function useProjectMedia(projectId: string, token: string) {
  const [media, setMedia] = useState<MediaAsset[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const active = useRef(true);
  const locked = useRef(false);

  async function refresh() {
    if (!projectId || locked.current) return;
    locked.current = true;
    setLoading(true);
    setError(null);
    try {
      const result = await api.listMedia(projectId, token);
      if (active.current) setMedia(result);
    } catch (reason) {
      if (active.current) { setMedia([]); setError(reason); }
    } finally {
      locked.current = false;
      if (active.current) setLoading(false);
    }
  }

  useEffect(() => {
    active.current = true;
    void refresh();
    return () => { active.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, token]);

  async function upload(file: File): Promise<MediaAsset> {
    const asset = await api.uploadMedia(projectId, file, token);
    setMedia((items) => [...items.filter((item) => item.id !== asset.id), asset]);
    return asset;
  }

  const videos = useMemo(() => media.filter((asset) => asset.content_type.startsWith("video/")), [media]);
  const audio = useMemo(() => media.filter((asset) => asset.content_type.startsWith("audio/")), [media]);
  const diagnostics = error ? errorDetails(error) : null;
  return { media, videos, audio, loading, error, diagnostics, refresh, upload, setMedia };
}
