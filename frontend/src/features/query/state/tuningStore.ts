import { create } from "zustand";
import { AppConfig } from "@/core/config/env";

export interface TuningValues {
  alpha: number;
  beta: number;
  hybrid: boolean;
  reranking: boolean;
}

interface TuningState {
  /** Only what the user changed; everything else follows the backend defaults. */
  overrides: Partial<TuningValues>;
  setTuning: (values: Partial<TuningValues>) => void;
}

export const useTuningStore = create<TuningState>((set) => ({
  overrides: {},
  setTuning: (values) =>
    set((state) => ({ overrides: { ...state.overrides, ...values } })),
}));

export function resolveTuning(
  config: AppConfig,
  overrides: Partial<TuningValues>,
): TuningValues {
  const { alpha, beta, hybrid, reranking } = config.hyperparameters;
  return {
    alpha: alpha.default,
    beta: beta.default,
    hybrid: hybrid.default,
    reranking: reranking.default,
    ...overrides,
  };
}
