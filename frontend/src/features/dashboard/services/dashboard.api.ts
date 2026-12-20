import { apiClient } from "@/core/api/client";
import { ListDocumentsResponse, UploadResponse } from "../types";
import { AppConfig, ConfigSchema, DEFAULT_APP_CONFIG } from "@/core/config/env";

export const DashboardAPI = {
  /**
   * Fetches dynamic UI capability config from the backend, falling back to the
   * built-in defaults so the page still renders when the backend is offline.
   */
  getConfig: async (): Promise<AppConfig> => {
    try {
      const response = await apiClient.get<never, { data: unknown }>("/config");
      return ConfigSchema.parse(response.data);
    } catch (error) {
      console.warn("Using default config:", error);
      return DEFAULT_APP_CONFIG;
    }
  },

  listDocuments: async (): Promise<ListDocumentsResponse> => {
    return await apiClient.get<never, ListDocumentsResponse>("/documents");
  },

  uploadDocument: async (file: File): Promise<UploadResponse> => {
    const formData = new FormData();
    formData.append("file", file);

    return await apiClient.post<never, UploadResponse>(
      "/documents/upload",
      formData,
      {
        headers: { "Content-Type": "multipart/form-data" },
        // extended timeout for uploads
        timeout: 300000,
      },
    );
  },
};
