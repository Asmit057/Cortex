"use client";

import { useAppConfig } from "../hooks/useDashboard";
import { resolveTuning, useTuningStore } from "@/features/query/state/tuningStore";
import { Card, CardHeader, CardTitle, CardContent } from "@/shared/ui/card";
import { Slider } from "@/shared/ui/slider";
import { Toggle } from "@/shared/ui/toggle";
import { Skeleton } from "@/shared/ui/skeleton";
import { Search, SlidersHorizontal } from "lucide-react";

export function DynamicQueryPanel() {
  const { data: config, isLoading } = useAppConfig();
  const { overrides, setTuning } = useTuningStore();

  if (isLoading) {
    return <DynamicQueryPanelSkeleton />;
  }

  if (!config) {
    return (
      <Card className='border-error bg-error/10'>
        <CardContent className='p-4 text-center text-errorForeground'>
          <p className='text-sm font-medium'>
            Failed to load system configuration.
          </p>
        </CardContent>
      </Card>
    );
  }

  const { hyperparameters } = config;
  const tuning = resolveTuning(config, overrides);

  return (
    <Card className='w-full'>
      <CardHeader className='flex flex-row items-center justify-between pb-2'>
        <div className='flex flex-col space-y-1'>
          <CardTitle className='flex items-center gap-2 text-lg'>
            <SlidersHorizontal className='h-5 w-5 text-primary' />
            Hyperparameters
          </CardTitle>
          <p className='text-sm text-muted-foreground'>
            Applied to your next query.
          </p>
        </div>
      </CardHeader>
      <CardContent className='grid gap-6'>
        {/* Dynamic Sliders */}
        <div className='grid gap-4 md:grid-cols-2'>
          {/* Alpha Row */}
          <div className='space-y-3'>
            <div className='flex items-center justify-between'>
              <label className='text-sm font-medium leading-none text-foreground peer-disabled:cursor-not-allowed peer-disabled:opacity-70'>
                Alpha Weight
              </label>
              <span className='font-mono text-xs text-muted-foreground'>
                {tuning.alpha.toFixed(2)}
              </span>
            </div>
            <Slider
              min={hyperparameters.alpha.min}
              max={hyperparameters.alpha.max}
              step={hyperparameters.alpha.step}
              value={[tuning.alpha]}
              onValueChange={([alpha]) => setTuning({ alpha })}
              aria-label='Alpha weight'
            />
            <p className='text-xs text-muted-foreground'>
              {hyperparameters.alpha.description}
            </p>
          </div>

          {/* Beta Row */}
          <div className='space-y-3'>
            <div className='flex items-center justify-between'>
              <label className='text-sm font-medium leading-none text-foreground peer-disabled:cursor-not-allowed peer-disabled:opacity-70'>
                Beta (BM25)
              </label>
              <span className='font-mono text-xs text-muted-foreground'>
                {tuning.beta.toFixed(2)}
              </span>
            </div>
            <Slider
              min={hyperparameters.beta.min}
              max={hyperparameters.beta.max}
              step={hyperparameters.beta.step}
              value={[tuning.beta]}
              onValueChange={([beta]) => setTuning({ beta })}
              disabled={!tuning.hybrid}
              aria-label='Beta weight'
            />
            <p className='text-xs text-muted-foreground'>
              {hyperparameters.beta.description}
            </p>
          </div>
        </div>

        {/* Dynamic Toggles */}
        <div className='grid gap-4 md:grid-cols-2'>
          {/* Hybrid Toggle */}
          <div className='flex flex-row items-center justify-between rounded-lg border border-border p-4 shadow-sm transition-colors hover:bg-surface'>
            <div className='space-y-0.5'>
              <label className='text-sm font-medium text-foreground'>
                Hybrid Search
              </label>
              <p className='text-xs text-muted-foreground'>
                {hyperparameters.hybrid.description}
              </p>
            </div>
            <Toggle
              checked={tuning.hybrid}
              onCheckedChange={(hybrid) => setTuning({ hybrid })}
              aria-label='Hybrid search'
            />
          </div>

          {/* Reranking Toggle */}
          <div className='flex flex-row items-center justify-between rounded-lg border border-border p-4 shadow-sm transition-colors hover:bg-surface'>
            <div className='space-y-0.5'>
              <label className='text-sm font-medium text-foreground'>
                Neural Reranking
              </label>
              <p className='text-xs text-muted-foreground'>
                {hyperparameters.reranking.description}
              </p>
            </div>
            <Toggle
              checked={tuning.reranking}
              onCheckedChange={(reranking) => setTuning({ reranking })}
              aria-label='Neural reranking'
            />
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function DynamicQueryPanelSkeleton() {
  return (
    <Card className='w-full'>
      <CardHeader className='flex flex-row items-center justify-between pb-2'>
        <div className='flex flex-col space-y-2'>
          <Skeleton className='h-6 w-32' />
          <Skeleton className='h-4 w-48' />
        </div>
      </CardHeader>
      <CardContent className='grid gap-6'>
        <div className='grid gap-4 md:grid-cols-2'>
          <div className='space-y-3'>
            <Skeleton className='h-4 w-full' />
            <Skeleton className='h-2 w-full' />
          </div>
          <div className='space-y-3'>
            <Skeleton className='h-4 w-full' />
            <Skeleton className='h-2 w-full' />
          </div>
        </div>
        <div className='grid gap-4 md:grid-cols-2'>
          <Skeleton className='h-16 w-full rounded-lg' />
          <Skeleton className='h-16 w-full rounded-lg' />
        </div>
      </CardContent>
    </Card>
  );
}
