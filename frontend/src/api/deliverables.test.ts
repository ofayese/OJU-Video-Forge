import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import type { DeliverableList } from "./types";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const listing: DeliverableList = {
  project_id: "project/one",
  role: "owner",
  deliverables: [],
  total: 0,
  limit: 100,
  offset: 0,
  excluded_count: 0,
};

describe("deliverables client", () => {
  it("lists project deliverables through the membership-authorized route", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(listing));
    const client = new ApiClient("http://localhost:8000", fetcher);

    await client.listDeliverables("project/one", "token");

    const [url, options] = fetcher.mock.calls[0] ?? [];
    expect(url).toBe("http://localhost:8000/v1/projects/project%2Fone/deliverables");
    expect(new Headers(options?.headers).get("Authorization")).toBe("Bearer token");
    expect(options?.cache).toBe("no-store");
    expect(options?.credentials).toBe("omit");
  });

  it("sends pagination as query parameters", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ ...listing, project_id: "p" }));
    const client = new ApiClient("", fetcher);

    await client.listDeliverables("p", "token", { limit: 25, offset: 50 });

    const url = new URL(String(fetcher.mock.calls[0]?.[0]), "http://local");
    expect(url.pathname).toBe("/v1/projects/p/deliverables");
    expect(url.searchParams.get("limit")).toBe("25");
    expect(url.searchParams.get("offset")).toBe("50");
  });

  it("rejects a listing whose project identity does not match the request", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ ...listing, project_id: "another-project" }),
    );
    const client = new ApiClient("", fetcher);
    await expect(client.listDeliverables("project/one", "token"))
      .rejects.toMatchObject({ status: 409 });
  });

  it("mints a media ticket with a POST and the bearer, never the bearer in the URL", async () => {
    const ticket = {
      ticket: "payload.signature", expires_at: "2030-01-01T00:00:00Z", expires_in: 600,
      url: "/v1/projects/p/deliverables/j/preview/a", artifact_id: "a",
      sha256: "a".repeat(64), media_type: "video/mp4", access: "approved_delivery",
    };
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(ticket));
    const client = new ApiClient("", fetcher);

    const issued = await client.createMediaTicket("p", "j", "a", "session-token");

    expect(issued.ticket).toBe("payload.signature");
    const [url, options] = fetcher.mock.calls[0] ?? [];
    expect(url).toBe("/v1/projects/p/deliverables/j/access-ticket/a");
    expect(options?.method).toBe("POST");
    expect(String(url)).not.toContain("session-token");
    expect(new Headers(options?.headers).get("Authorization")).toBe("Bearer session-token");
  });

  it("downloads an artifact as bytes with the server-provided filename", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response("video-bytes", {
      status: 200,
      headers: {
        "Content-Type": "video/mp4",
        "Content-Disposition": 'attachment; filename="video.mp4"',
      },
    }));
    const client = new ApiClient("", fetcher);

    const result = await client.downloadDeliverable("p", "j", "a", "token");

    expect(await result.blob.text()).toBe("video-bytes");
    expect(result.filename).toBe("video.mp4");
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/projects/p/deliverables/j/artifacts/a");
  });

  it("sanitizes a hostile Content-Disposition filename", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response("zip", {
      status: 200,
      headers: { "Content-Disposition": 'attachment; filename="../../evil.zip"' },
    }));
    const client = new ApiClient("", fetcher);
    const result = await client.downloadDeliverablePackage("p", "j", "token");
    expect(result.filename).toBe("evil.zip");
    expect(result.filename).not.toContain("..");
    expect(result.filename).not.toContain("/");
  });

  it("falls back to a neutral name when no filename is supplied", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response("zip", { status: 200 }));
    const client = new ApiClient("", fetcher);
    expect((await client.downloadDeliverablePackage("p", "j", "token")).filename).toBe("download");
  });

  it("surfaces authorization failures without returning bytes", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ detail: "Artifact not found" }, 404),
    );
    const client = new ApiClient("", fetcher);
    await expect(client.downloadDeliverable("p", "j", "forged", "token"))
      .rejects.toMatchObject({ status: 404, message: "Artifact not found" });
  });

  it("clears the session on 401 during a download but not on 403", async () => {
    const expired = vi.fn();
    const unauthorized = new ApiClient("", vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ detail: "Not authenticated" }, 401),
    ));
    unauthorized.setUnauthorizedHandler(expired);
    await expect(unauthorized.downloadDeliverablePackage("p", "j", "token")).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledExactlyOnceWith("token");

    const denied = vi.fn();
    const forbidden = new ApiClient("", vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ detail: "This output is not approved for delivery" }, 403),
    ));
    forbidden.setUnauthorizedHandler(denied);
    await expect(forbidden.downloadDeliverable("p", "j", "a", "token")).rejects.toMatchObject({ status: 403 });
    expect(denied).not.toHaveBeenCalled();
  });
});
