"use client";

import { ApiError, api, useApi } from "@/lib/api";
import type { components } from "@/lib/api-schema";

type LoginView = components["schemas"]["LoginView"];

export const MIN_USERNAME = 3;
export const MIN_PASSWORD = 6;

/** The sign-in login at `url` (a patient's or a family contact's). `save` and `remove` throw on failure. */
export function useLogin(url: string) {
  const login = useApi<LoginView>(url, 0);
  // 404 = no login yet; anything else that failed is a real error.
  const notSet = login.error instanceof ApiError && login.error.status === 404;

  return {
    current: login.data?.username ?? null,
    notSet,
    failed: !!login.error && !notSet,
    async save(username: string, password: string) {
      await api(url, { method: "PUT", json: { username, password } });
      await login.mutate({ username }, { revalidate: true });
    },
    async remove() {
      await api(url, { method: "DELETE" });
      await login.mutate(undefined, { revalidate: true });
    },
  };
}
