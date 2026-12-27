import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  XCircle,
} from 'lucide-react';
import { apiFetch, getToken } from '../api';
import { OrderPreview, OrderRecord, ToolTraceEntry } from '../types';

const STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'] as const;

export function ToolTracePanel({ trace }: { trace: ToolTraceEntry[] }) {
  const [open, setOpen] = useState(false);
  if (!trace || trace.length === 0) return null;
  const blockedCount = trace.filter((t) => t.guardrail_blocked).length;
  const injCount = trace.filter((t) => t.injection_detected).length;

  return (
    <div className="mb-2">
      <button
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-1 rounded-full bg-slate-800/80 hover:bg-slate-800 border border-slate-700/70 text-slate-300 transition"
      >
        {open ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
        <Terminal className="w-3 h-3 text-brand-400" />
        {trace.length} MCP tool call{trace.length > 1 ? 's' : ''}
        {blockedCount > 0 && (
          <span className="ml-1 px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[10px]">
            {blockedCount} guardrail
          </span>
        )}
        {injCount > 0 && (
          <span className="ml-1 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px]">
            {injCount} injection blocked
          </span>
        )}
      </button>

      {open && (
        <div className="mt-2 space-y-1.5 rounded-xl bg-slate-950/70 border border-slate-800 p-2.5 text-[11px]">
          {trace.map((t, i) => (
            <div key={i} className="flex flex-col gap-0.5 border-b border-slate-800/70 last:border-0 pb-1.5 last:pb-0">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-mono text-brand-400 font-semibold">
                  {t.guardrail_blocked ? (
                    <ShieldAlert className="w-3.5 h-3.5 text-rose-400" />
                  ) : (
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                  )}
                  {t.tool}
                  {t.injection_detected && (
                    <span className="font-sans px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px]">
                      Injection neutralized
                    </span>
                  )}
                </div>
                <span className="text-slate-500 tabular-nums">{t.latency_ms}ms</span>
              </div>
              <div className="text-slate-400 font-mono truncate">{JSON.stringify(t.args)}</div>
              <div className={t.guardrail_blocked ? 'text-rose-300' : 'text-slate-300'}>{t.summary}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function OrderPreviewCard({
  preview,
  disabled,
  onConfirm,
  onCancel,
}: {
  preview: OrderPreview;
  disabled?: boolean;
  onConfirm: (isHighValueSecondConfirm: boolean) => void;
  onCancel: () => void;
}) {
  const [hvStep, setHvStep] = useState(false);

  return (
    <div className="mt-3 rounded-2xl bg-[#10141f] border border-brand-500/40 p-4 space-y-3 shadow-lg">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-[11px] uppercase tracking-wider font-semibold text-brand-400">
            Order Preview · Confirmation Required
          </div>
          <div className="text-sm font-bold text-white mt-0.5">{preview.restaurant.name}</div>
          <div className="text-xs text-slate-400 flex items-center gap-1 mt-0.5">
            <Clock className="w-3 h-3" /> ~{preview.eta_minutes} min · {preview.delivery_address}
          </div>
        </div>
        <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-400">
          {preview.confirmation_id.slice(0, 10)}…
        </span>
      </div>

      <div className="divide-y divide-slate-800/80 text-xs">
        {preview.items.map((it) => (
          <div key={it.dish_id} className="py-1.5 flex justify-between">
            <span>
              <span className="font-semibold text-slate-200">{it.quantity}×</span> {it.name}
            </span>
            <span className="tabular-nums text-slate-300">₹{it.line_total}</span>
          </div>
        ))}
      </div>

      <div className="border-t border-slate-800 pt-2 space-y-1 text-xs text-slate-400">
        <div className="flex justify-between">
          <span>Subtotal</span>
          <span>₹{preview.subtotal}</span>
        </div>
        <div className="flex justify-between">
          <span>Delivery</span>
          <span>{preview.delivery_fee === 0 ? 'FREE' : `₹${preview.delivery_fee}`}</span>
        </div>
        <div className="flex justify-between">
          <span>GST (5%)</span>
          <span>₹{preview.taxes}</span>
        </div>
        <div className="flex justify-between text-sm font-bold text-white pt-1">
          <span>Total</span>
          <span className="tabular-nums">₹{preview.total}</span>
        </div>
      </div>

      {preview.warnings.length > 0 && (
        <div className="rounded-xl bg-amber-500/10 border border-amber-500/40 p-2.5 text-xs text-amber-300 space-y-1">
          {preview.warnings.map((w, i) => (
            <div key={i} className="flex items-start gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{w}</span>
            </div>
          ))}
        </div>
      )}

      {!disabled && (
        <div className="flex gap-2 pt-1">
          {preview.requires_high_value_confirm && !hvStep ? (
            <button
              onClick={() => setHvStep(true)}
              className="flex-1 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold transition"
            >
              Review ₹{preview.total} (Over ₹2,000)
            </button>
          ) : (
            <button
              onClick={() => onConfirm(preview.requires_high_value_confirm)}
              className="flex-1 py-2 rounded-xl gradient-brand text-white text-xs font-bold hover:opacity-95 transition"
            >
              {preview.requires_high_value_confirm
                ? `Yes, Confirm ₹${preview.total} Order`
                : `Confirm & Place Order (₹${preview.total})`}
            </button>
          )}
          <button
            onClick={onCancel}
            className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-300 transition"
          >
            Cancel
          </button>
        </div>
      )}
    </div>
  );
}

export function LiveOrderTrackerCard({ initialOrder }: { initialOrder: OrderRecord }) {
  const [order, setOrder] = useState<OrderRecord>(initialOrder);
  const [cancelling, setCancelling] = useState(false);

  useEffect(() => {
    setOrder(initialOrder);
    if (initialOrder.status === 'DELIVERED' || initialOrder.status === 'CANCELLED') return;
    const token = getToken();
    const es = new EventSource(
      `/api/orders/${encodeURIComponent(initialOrder.order_id)}/stream?token=${encodeURIComponent(token || '')}`,
    );
    es.onmessage = (ev) => {
      try {
        const next = JSON.parse(ev.data) as OrderRecord;
        setOrder(next);
        if (next.status === 'DELIVERED' || next.status === 'CANCELLED') {
          es.close();
        }
      } catch {
        // ignore
      }
    };
    es.onerror = () => {
      es.close();
    };
    return () => es.close();
  }, [initialOrder.order_id]);

  const handleCancel = async () => {
    setCancelling(true);
    try {
      const res = await apiFetch<{ order: OrderRecord }>(`/api/orders/${order.order_id}/cancel`, {
        method: 'POST',
      });
      setOrder(res.order);
    } catch {
      // handled silently via refreshed status
    } finally {
      setCancelling(false);
    }
  };

  const isCancelled = order.status === 'CANCELLED';
  const idx = STEPS.indexOf(order.status as any);

  return (
    <div className="mt-3 rounded-2xl bg-[#10141f] border border-emerald-500/35 p-4 space-y-3 shadow-lg">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
            {isCancelled ? (
              <XCircle className="w-3.5 h-3.5 text-rose-400" />
            ) : (
              <CheckCircle2 className="w-3.5 h-3.5" />
            )}
            <span className={isCancelled ? 'text-rose-400' : ''}>Live Order · {order.status.replace(/_/g, ' ')}</span>
          </div>
          <div className="text-sm font-bold text-white mt-0.5">{order.restaurant_name}</div>
          <div className="text-xs text-slate-400">
            {order.order_id} · ₹{order.total} · ETA ~{order.eta_minutes} min
          </div>
        </div>
        {order.cancellable && (
          <button
            disabled={cancelling}
            onClick={handleCancel}
            className="px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 text-[11px] font-semibold"
          >
            {cancelling ? '…' : 'Cancel'}
          </button>
        )}
      </div>

      {!isCancelled && (
        <div className="grid grid-cols-5 gap-1.5 pt-1">
          {STEPS.map((step, i) => {
            const done = i <= idx;
            return (
              <div key={step} className="space-y-1">
                <div
                  className={`h-1.5 rounded-full transition-all duration-500 ${
                    done ? 'bg-emerald-400' : 'bg-slate-800'
                  }`}
                />
                <div
                  className={`text-[9px] font-medium truncate ${
                    done ? 'text-emerald-300' : 'text-slate-500'
                  }`}
                >
                  {step.replace(/_/g, ' ')}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {order.events?.length > 0 && (
        <div className="text-[11px] text-slate-400 border-t border-slate-800 pt-2">
          Latest: <span className="text-slate-200">{order.events[order.events.length - 1].note}</span>
        </div>
      )}
    </div>
  );
}
