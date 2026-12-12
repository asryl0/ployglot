import React, { useState } from 'react';
import { AlertTriangle, Check, ShieldAlert, Sparkles, Trash2, X, Zap } from 'lucide-react';
import { api } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';
import type { QuotaMetric } from '../types/api';

function barColor(status: QuotaMetric['status']): string {
  if (status === 'exhausted') return 'bg-[#EF4444]';
  if (status === 'warning') return 'bg-[#F59E0B]';
  return 'bg-[#10B981]';
}

function textColor(status: QuotaMetric['status']): string {
  if (status === 'exhausted') return 'text-[#EF4444]';
  if (status === 'warning') return 'text-[#F59E0B]';
  return 'text-[#10B981]';
}

function quotaWidthPct(m: QuotaMetric): number {
  if (m.limit === null || m.limit <= 0) return 18;
  return Math.min(100, Math.max(0, Math.round((m.used / m.limit) * 100)));
}

const METRIC_LABELS: Record<string, string> = {
  active_files: 'Active Workspace Files',
  ai_debug_daily: 'AI Debug & Auto-Correct (Daily)',
  executions_daily: 'Sandbox Executions (Daily)',
  flowcharts_daily: 'Visual Flowcharts (Daily)',
};

export const LimitReachedModal: React.FC = () => {
  const { entitlements, limitModal, setEntitlements, setLimitModal, setToastError } = useIdeStore();
  const [upgrading, setUpgrading] = useState(false);

  if (!limitModal) return null;

  const isExhausted = limitModal.error === 'QUOTA_EXCEEDED' || limitModal.error === 'BURST_RATE_LIMITED';
  const isOverview = limitModal.error === 'PLAN_OVERVIEW';
  const isPro = (entitlements?.plan || limitModal.plan) === 'pro';

  const handleUpgrade = async () => {
    setUpgrading(true);
    try {
      const next = await api.upgradePlan('pro');
      setEntitlements(next);
      setLimitModal(null);
      setToastError(null);
    } catch (err) {
      setToastError(err instanceof Error ? err.message : 'Unable to switch plan.');
    } finally {
      setUpgrading(false);
    }
  };

  const quotaEntries = entitlements
    ? ([
        ['active_files', entitlements.quotas.active_files],
        ['ai_debug_daily', entitlements.quotas.ai_debug_daily],
        ['executions_daily', entitlements.quotas.executions_daily],
        ['flowcharts_daily', entitlements.quotas.flowcharts_daily],
      ] as Array<[string, QuotaMetric]>)
    : [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl rounded-xl border border-white/[0.12] bg-[#101010]/95 backdrop-blur-xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-white/[0.09] bg-[#080808]/80 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div
              className={`flex h-8 w-8 items-center justify-center rounded-lg border ${
                isExhausted
                  ? 'border-[#EF4444]/40 bg-[#EF4444]/10 text-[#EF4444]'
                  : isOverview
                  ? 'border-white/[0.14] bg-white/[0.04] text-[#10B981]'
                  : 'border-[#F59E0B]/40 bg-[#F59E0B]/10 text-[#F59E0B]'
              }`}
            >
              {isExhausted ? <ShieldAlert className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
            </div>
            <div>
              <h2 className="text-sm font-semibold text-[#F2F2F2]">
                {limitModal.error === 'QUOTA_EXCEEDED'
                  ? 'Plan Quota Limit Reached'
                  : limitModal.error === 'FILE_SIZE_LIMIT_EXCEEDED'
                  ? 'File Size Limit Exceeded'
                  : limitModal.error === 'BURST_RATE_LIMITED'
                  ? 'Burst Rate Limit Reached'
                  : 'Workspace Quota & Plan Overview'}
              </h2>
              <p className="text-[11px] text-[#A0A0A0]">
                Current Tier:{' '}
                <span className="font-semibold uppercase text-[#F2F2F2]">
                  {entitlements?.plan || limitModal.plan}
                </span>
                {entitlements?.resets_at_utc ? ` · Daily UTC Reset: ${entitlements.resets_at_utc.slice(0, 16).replace('T', ' ')}Z` : ''}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setLimitModal(null)}
            className="rounded-lg p-1 text-[#A0A0A0] hover:bg-white/[0.07] hover:text-[#F2F2F2]"
            aria-label="Close quota modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Alert Banner */}
        <div className="p-5 space-y-4">
          {limitModal.message && (
            <div
              className={`rounded-lg border px-3.5 py-2.5 text-xs ${
                isExhausted
                  ? 'border-[#EF4444]/40 bg-[#EF4444]/[0.08] text-[#F2F2F2]'
                  : isOverview
                  ? 'border-white/[0.1] bg-white/[0.03] text-[#F2F2F2]'
                  : 'border-[#F59E0B]/40 bg-[#F59E0B]/[0.08] text-[#F2F2F2]'
              }`}
            >
              <div className="font-medium text-[#F2F2F2]">{limitModal.message}</div>
              {typeof limitModal.remaining_slots === 'number' && typeof limitModal.requested === 'number' && (
                <div className="mt-1 text-[11px] text-[#A0A0A0]">
                  Requested: <span className="font-mono text-[#F2F2F2]">{limitModal.requested}</span> · Remaining slots:{' '}
                  <span className="font-mono text-[#F59E0B]">{limitModal.remaining_slots}</span>
                </div>
              )}
            </div>
          )}

          {/* Live Quota Bars */}
          {quotaEntries.length > 0 && (
            <div className="rounded-lg border border-white/[0.09] bg-[#080808]/80 p-3.5 space-y-3">
              <div className="text-[11px] font-medium uppercase tracking-wider text-[#A0A0A0]">
                Live Entitlement Usage
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {quotaEntries.map(([key, metric]) => (
                  <div key={key} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-[#A0A0A0]">{METRIC_LABELS[key] || key}</span>
                      <span className={`font-mono font-semibold ${textColor(metric.status)}`}>
                        {metric.limit === null ? `${metric.used} / ∞` : `${metric.used} / ${metric.limit}`}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.05] border border-white/[0.08]">
                      <div
                        className={`h-full transition-all ${barColor(metric.status)}`}
                        style={{ width: `${quotaWidthPct(metric)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Free vs Pro Comparison */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-white/[0.09] bg-white/[0.02] p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-[#A0A0A0]">Free Tier</span>
                {!isPro && (
                  <span className="rounded border border-white/[0.12] bg-white/[0.04] px-2 py-0.5 text-[10px] font-medium text-[#F2F2F2]">
                    Current
                  </span>
                )}
              </div>
              <ul className="space-y-1.5 text-xs text-[#A0A0A0]">
                <li>5 Active Workspace Files (256 KB max)</li>
                <li>10 AI Debug / Auto-Correct runs / day</li>
                <li>30 Sandbox Executions / day</li>
                <li>10 Visual Flowcharts / day</li>
              </ul>
            </div>

            <div className="rounded-lg border border-white/[0.18] bg-white/[0.035] p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#F2F2F2]">
                  <Sparkles className="h-3.5 w-3.5 text-[#10B981]" />
                  Pro Tier
                </span>
                {isPro && (
                  <span className="rounded border border-[#10B981]/40 bg-[#10B981]/10 px-2 py-0.5 text-[10px] font-semibold text-[#10B981]">
                    Active
                  </span>
                )}
              </div>
              <ul className="space-y-1.5 text-xs text-[#F2F2F2]">
                <li className="flex items-center gap-1.5">
                  <Check className="h-3.5 w-3.5 text-[#10B981]" /> Unlimited Files (soft cap 500, 5 MB max)
                </li>
                <li className="flex items-center gap-1.5">
                  <Check className="h-3.5 w-3.5 text-[#10B981]" /> 250 AI Debug / Auto-Correct runs / day
                </li>
                <li className="flex items-center gap-1.5">
                  <Check className="h-3.5 w-3.5 text-[#10B981]" /> 500 Sandbox Executions / day
                </li>
                <li className="flex items-center gap-1.5">
                  <Check className="h-3.5 w-3.5 text-[#10B981]" /> Unlimited Flowcharts & 60 req/min burst
                </li>
              </ul>
            </div>
          </div>
        </div>

        {/* Footer CTAs */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.09] bg-[#080808]/80 px-5 py-3">
          <div className="flex items-center gap-2 text-[11px] text-[#A0A0A0]">
            <Trash2 className="h-3.5 w-3.5 text-[#F59E0B]" />
            <span>Delete unused files in Explorer to immediately recover slots.</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setLimitModal(null)}
              className="rounded-lg border border-white/[0.1] bg-white/[0.03] px-3 py-1.5 text-xs font-medium text-[#A0A0A0] hover:text-[#F2F2F2]"
            >
              Close
            </button>
            {!isPro && (
              <button
                type="button"
                disabled={upgrading}
                onClick={() => void handleUpgrade()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-white/25 bg-gradient-to-b from-white/[0.14] to-white/[0.05] px-3.5 py-1.5 text-xs font-semibold text-[#F2F2F2] hover:border-white/40 disabled:opacity-60"
              >
                <Zap className="h-3.5 w-3.5 text-[#10B981]" />
                <span>{upgrading ? 'Activating Pro...' : 'Upgrade to Pro'}</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
