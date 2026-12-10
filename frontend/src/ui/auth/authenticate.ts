import type { AuthSession, User } from "../../api/types";

/**
 * The subset of the API client the sign-in/registration flow needs. Kept as an
 * interface so the transition can be unit-tested without a live backend and so
 * `App` keeps using the same `api` singleton at runtime.
 */
export interface AuthApi {
  register(credentials: { username: string; password: string }): Promise<User>;
  login(credentials: { username: string; password: string }): Promise<AuthSession>;
  currentUser(token: string): Promise<User>;
}

export interface AuthResult {
  token: string;
  username: string;
}

/**
 * Register (optionally), sign in, and resolve the session identity.
 *
 * Registration and login are separate operations: registering an account never
 * yields a session, so a successful register is always followed by a login. A
 * duplicate account (HTTP 409) is surfaced to the caller as an error rather than
 * being swallowed, so the login screen can show an accurate message.
 *
 * A response without an access token is treated as a failure instead of being
 * stored — an empty token would otherwise "succeed" into a broken session.
 */
export async function authenticateUser(
  api: AuthApi,
  username: string,
  password: string,
  register: boolean,
): Promise<AuthResult> {
  if (register) await api.register({ username, password });
  const result = await api.login({ username, password });
  if (!result.access_token) throw new Error("No access token returned.");
  const user = result.user ?? await api.currentUser(result.access_token);
  return { token: result.access_token, username: user.username };
}
