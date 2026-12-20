import { useState, useCallback, useRef } from "react";
import { fetchEventSource } from "@microsoft/fetch-event-source";
import { QueryRequestPayload, QueryResponse } from "../types";
import { LOGIN_REQUIRED_EVENT } from "@/core/api/client";
import { API_V1_URL } from "@/core/config/api";
import { toast } from "sonner";

export function useQueryStream() {
  const [streamedAnswer, setStreamedAnswer] = useState("");
  const [isQuerying, setIsQuerying] = useState(false);
  const [finalResponse, setFinalResponse] = useState<QueryResponse | null>(
    null,
  );

  const abortControllerRef = useRef<AbortController | null>(null);

  const triggerQuery = useCallback(
    (payload: QueryRequestPayload) => {
      setIsQuerying(true);
      setStreamedAnswer("");
      setFinalResponse(null);

      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const ctrl = new AbortController();
      abortControllerRef.current = ctrl;

      // We build the response progressively as SSE yields telemetry chunks
      const aggregatedResponse: Partial<QueryResponse> = {
        query: payload.query,
        contradictions: [],
        response_text: "",
        citations: [],
        chunk_scores: [],
        timing: { total_ms: 0, stages: [] },
      };

      // Set once the backend sent "done" or "error"
      let settled = false;

      fetchEventSource(`${API_V1_URL}/query/stream`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
        signal: ctrl.signal,
        openWhenHidden: true,
        async onopen(response) {
          if (response.ok) return;
          if (response.status === 401) {
            window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
          }
          const body = await response.json().catch(() => null);
          throw new Error(
            body?.error?.message || `Query failed (HTTP ${response.status})`,
          );
        },
        onmessage(msg) {
          try {
            const data = JSON.parse(msg.data);

            if (msg.event === "stage") {
              aggregatedResponse.timing!.stages.push({
                stage: data.stage,
                duration_ms: data.duration_ms,
              });
            } else if (msg.event === "metrics") {
              aggregatedResponse.confidence = data.confidence;
              aggregatedResponse.retrieval_metrics = data.retrieval_metrics;
              aggregatedResponse.contradictions = data.contradictions;
            } else if (msg.event === "chunk") {
              aggregatedResponse.chunk_scores!.push(data);
            } else if (msg.event === "answer") {
              const text = data.text || "";
              setStreamedAnswer((prev) => prev + text);
              aggregatedResponse.response_text += text;
            } else if (msg.event === "citations") {
              aggregatedResponse.citations = data;
            } else if (msg.event === "done") {
              aggregatedResponse.response_id = data.query_id;
              aggregatedResponse.timing!.total_ms = data.total_ms;

              settled = true;
              setFinalResponse(aggregatedResponse as QueryResponse);
              setIsQuerying(false);
              ctrl.abort(); // Close stream gracefully
            } else if (msg.event === "error") {
              settled = true;
              toast.error(
                data.message || "An error occurred during query execution",
              );
              setIsQuerying(false);
              ctrl.abort();
            }
          } catch (err) {
            console.error("Error parsing SSE message:", err);
          }
        },
        onclose() {
          // The server closed the stream without finishing the answer
          if (!settled) {
            toast.error("The connection closed before the answer was complete.");
            setIsQuerying(false);
          }
        },
        onerror(err) {
          // Browsers report an unreachable host as a bare TypeError
          toast.error(
            err instanceof TypeError ?
              "Can't reach the CortexDocs backend."
            : err.message || "Failed to establish streaming connection.",
          );
          setIsQuerying(false);
          throw err; // Stop fetchEventSource from automatically retrying
        },
      }).catch(() => {
        // Already reported in onerror
      });
    },
    [],
  );

  const abortQuery = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsQuerying(false);
    }
  }, []);

  return {
    streamedAnswer,
    isQuerying,
    finalResponse,
    triggerQuery,
    abortQuery,
  };
}
