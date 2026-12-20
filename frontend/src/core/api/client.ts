import axios from "axios";
import { API_V1_URL } from "@/core/config/api";

export const apiClient = axios.create({
  baseURL: API_V1_URL,
  // A hosted backend may first have to start up
  timeout: 60000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    // If the backend returned a structured error, extract it.
    const message =
      error.response?.data?.error?.message ||
      error.message ||
      "Unknown error occurred";
    return Promise.reject(new Error(message));
  },
);
