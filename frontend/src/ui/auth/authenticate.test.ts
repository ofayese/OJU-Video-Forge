import { describe, expect, it, vi } from "vitest";
import { authenticateUser, type AuthApi } from "./authenticate";
import { ApiError } from "../../api/client";

function fakeApi(overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    register: vi.fn().mockResolvedValue({ id: "user-1", username: "tester" }),
    login: vi.fn().mockResolvedValue({
      access_token: "synthetic-token",
      user: { id: "user-1", username: "tester" },
    }),
    currentUser: vi.fn().mockResolvedValue({ id: "user-1", username: "tester" }),
    ...overrides,
  };
}

describe("authenticateUser — registration to session transition", () => {
  it("registers then signs in as two separate operations and returns the session", async () => {
    const api = fakeApi();
    const result = await authenticateUser(api, "tester", "synthetic-password", true);
    expect(api.register).toHaveBeenCalledTimes(1);
    expect(api.login).toHaveBeenCalledTimes(1);
    // register must be observed before login (registration does not yield a token).
    const registerOrder = (api.register as ReturnType<typeof vi.fn>).mock.invocationCallOrder[0];
    const loginOrder = (api.login as ReturnType<typeof vi.fn>).mock.invocationCallOrder[0];
    expect(registerOrder).toBeLessThan(loginOrder);
    expect(result).toEqual({ token: "synthetic-token", username: "tester" });
  });

  it("skips registration when signing in to an existing account", async () => {
    const api = fakeApi();
    await authenticateUser(api, "tester", "synthetic-password", false);
    expect(api.register).not.toHaveBeenCalled();
    expect(api.login).toHaveBeenCalledTimes(1);
  });

  it("surfaces a duplicate-account (409) conflict instead of silently staying on the form", async () => {
    const api = fakeApi({
      register: vi.fn().mockRejectedValue(
        new ApiError("Username is already registered", 409),
      ),
    });
    await expect(authenticateUser(api, "tester", "synthetic-password", true))
      .rejects.toThrow("Username is already registered");
    expect(api.login).not.toHaveBeenCalled();
  });

  it("rejects a login response with no access token so no broken session is stored", async () => {
    const api = fakeApi({
      login: vi.fn().mockResolvedValue({ access_token: "", user: { id: "u", username: "u" } }),
    });
    await expect(authenticateUser(api, "tester", "synthetic-password", false))
      .rejects.toThrow("No access token returned.");
  });

  it("resolves the identity via currentUser when the login response omits it", async () => {
    const api = fakeApi({
      login: vi.fn().mockResolvedValue({ access_token: "synthetic-token" }),
      currentUser: vi.fn().mockResolvedValue({ id: "user-9", username: "resolved" }),
    });
    const result = await authenticateUser(api, "tester", "synthetic-password", false);
    expect(api.currentUser).toHaveBeenCalledWith("synthetic-token");
    expect(result).toEqual({ token: "synthetic-token", username: "resolved" });
  });
});
