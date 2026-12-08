/**
 * MilestoneGantt: Interactive Gantt chart showing project milestones and slippage
 */

import { Card, CardHeader, CardBody } from '@/components/common/Card';
import { Badge } from '@/components/common/Badge';
import { AlertTriangle, CheckCircle, Clock } from 'lucide-react';
import { useState } from 'react';
import { cn } from '@/utils/cn';

interface Milestone {
  id: string;
  name: string;
  originalDate: string; // ISO date
  currentDate: string; // ISO date
  status: 'ontime' | 'warning' | 'critical';
}

interface MilestoneGanttProps {
  projectName: string;
  milestones: Milestone[];
}

/**
 * MilestoneGantt: Visual timeline with slippage indicators
 */
export function MilestoneGantt({ milestones }: MilestoneGanttProps) {
  const [selectedMilestone, setSelectedMilestone] = useState<string | null>(null);

  // Calculate days slipped
  const getSlippage = (milestone: Milestone) => {
    const original = new Date(milestone.originalDate);
    const current = new Date(milestone.currentDate);
    const daysDiff = Math.ceil((current.getTime() - original.getTime()) / (1000 * 60 * 60 * 24));
    return daysDiff;
  };

  // Determine status based on slippage
  const getStatus = (daysDiff: number): 'ontime' | 'warning' | 'critical' => {
    if (daysDiff <= 0) return 'ontime';
    if (daysDiff <= 180) return 'warning'; // 6 months
    return 'critical'; // >6 months
  };

  // Calculate timeline range
  const allDates = milestones.flatMap(m => [
    new Date(m.originalDate),
    new Date(m.currentDate)
  ]);
  const minDate = new Date(Math.min(...allDates.map(d => d.getTime())));
  const maxDate = new Date(Math.max(...allDates.map(d => d.getTime())));
  const timelineRange = maxDate.getTime() - minDate.getTime();

  // A single date (or every milestone on one day) has no range: place it at the start rather than at NaN
  const getPosition = (date: string) => {
    if (timelineRange <= 0) return 0;
    const dateTime = new Date(date).getTime();
    return Math.min(100, Math.max(0, ((dateTime - minDate.getTime()) / timelineRange) * 100));
  };

  const toneText = { ontime: 'text-success', warning: 'text-warning', critical: 'text-danger' } as const;
  const toneFill = { ontime: 'bg-success/60', warning: 'bg-warning/60', critical: 'bg-danger/60' } as const;
  const toneBorder = { ontime: 'border-success', warning: 'border-warning', critical: 'border-danger' } as const;

  return (
    <Card>
      <CardHeader title="Project Timeline & Milestones" />
      <CardBody>
        <div className="space-y-6">
          {/* Timeline Header */}
          <div className="text-xs text-muted tabular-nums">
            {minDate.toISOString().split('T')[0]} → {maxDate.toISOString().split('T')[0]}
          </div>

          {/* Gantt Bars */}
          <div className="space-y-4">
            {milestones.map((milestone) => {
              const slippage = getSlippage(milestone);
              const status = getStatus(slippage);
              const originalPos = getPosition(milestone.originalDate);
              const currentPos = getPosition(milestone.currentDate);

              return (
                <div
                  key={milestone.id}
                  className={cn(
                    'cursor-pointer rounded-lg border transition-colors',
                    selectedMilestone === milestone.id
                      ? 'border-primary bg-primary-soft'
                      : 'border-line hover:border-primary/50',
                  )}
                  onClick={() => setSelectedMilestone(
                    selectedMilestone === milestone.id ? null : milestone.id
                  )}
                >
                  {/* Milestone Label & Status */}
                  <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2">
                    <div className="flex min-w-0 items-center gap-2">
                      {status === 'ontime' && <CheckCircle className={cn('size-4 shrink-0', toneText[status])} aria-hidden="true" />}
                      {status === 'warning' && <Clock className={cn('size-4 shrink-0', toneText[status])} aria-hidden="true" />}
                      {status === 'critical' && <AlertTriangle className={cn('size-4 shrink-0', toneText[status])} aria-hidden="true" />}
                      <span className="truncate font-medium text-fg">{milestone.name}</span>
                    </div>
                    <Badge
                      tone={status === 'ontime' ? 'success' : status === 'warning' ? 'warning' : 'danger'}
                    >
                      {slippage === 0 ? 'On Time' : `${slippage} days late`}
                    </Badge>
                  </div>

                  {/* Timeline Visualization */}
                  <div className="px-4 py-3">
                    <div className="relative h-8 rounded bg-surface-2">
                      {/* Baseline (Original Date) */}
                      <div
                        className="absolute top-1.5 h-5 w-0.5 -translate-x-1/2 rounded-full bg-muted"
                        style={{ left: `${originalPos}%` }}
                        title={`Original: ${milestone.originalDate}`}
                      />

                      {/* Actual (Current Date) - Only show if different */}
                      {slippage !== 0 && (
                        <>
                          {/* Slippage Bar */}
                          <div
                            className={cn('absolute top-2.5 h-3 rounded-sm', toneFill[status])}
                            style={{
                              left: `${Math.min(originalPos, currentPos)}%`,
                              width: `${Math.abs(currentPos - originalPos)}%`,
                            }}
                            title={`Slippage: ${slippage} days`}
                          />

                          {/* Current Position Marker */}
                          <div
                            className={cn(
                              'absolute top-1.5 size-5 -translate-x-1/2 rounded-full border-2 bg-surface',
                              toneBorder[status],
                            )}
                            style={{ left: `${currentPos}%` }}
                            title={`Current: ${milestone.currentDate}`}
                          />
                        </>
                      )}
                    </div>

                    {/* Dates */}
                    <div className="mt-2 grid grid-cols-2 gap-4 text-xs text-muted">
                      <div>
                        <p className="font-medium">Original COD</p>
                        <p className="tabular-nums text-fg">{milestone.originalDate}</p>
                      </div>
                      <div>
                        <p className="font-medium">Current RCOD</p>
                        <p className="tabular-nums text-fg">{milestone.currentDate}</p>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Legend */}
          <div className="rounded-lg bg-surface-2 p-3 text-xs">
            <p className="font-medium text-fg">Legend</p>
            <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-muted">
              <div className="flex items-center gap-2">
                <div className="size-2.5 rounded-full bg-success" aria-hidden="true" />
                <span>On Time (≤ 0 days)</span>
              </div>
              <div className="flex items-center gap-2">
                <div className="size-2.5 rounded-full bg-warning" aria-hidden="true" />
                <span>Warning (1-180 days late)</span>
              </div>
              <div className="flex items-center gap-2">
                <div className="size-2.5 rounded-full bg-danger" aria-hidden="true" />
                <span>Critical (&gt; 180 days late)</span>
              </div>
            </div>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
