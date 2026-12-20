import axios from "axios";
import { API_V1_URL } from "@/core/config/api";

/** Sent on window when the backend rejects a request because of a missing login. */
export const LOGIN_REQUIRED_EVENT = "cortex:login-required";

export const apiClient = axios.create({
  baseURL: API_V1_URL,
  // A hosted backend may first have to start up
  timeout: 60000,
  withCredentials: true, // session cookie, also when the API is on another port
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (
      error.response?.status === 401 &&
      !error.config?.url?.endsWith("/auth/login")
    ) {
      window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    }
    // If the backend returned a structured error, extract it.
    const message =
      error.response?.data?.error?.message ||
      error.message ||
      "Unknown error occurred";
    return Promise.reject(new Error(message));
  },
);
