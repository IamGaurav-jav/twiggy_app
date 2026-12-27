import { useState } from 'react';
import { Check, Copy, KeyRound, X } from 'lucide-react';
import { ALLERGENS, apiFetch, CITIES, DIETS } from '../api';
import { UserProfile } from '../types';

export function ProfileModal({
  user,
  onClose,
  onSaved,
}: {
  user: UserProfile;
  onClose: () => void;
  onSaved: (u: UserProfile) => void;
}) {
  const [name, setName] = useState(user.name);
  const [city, setCity] = useState(user.city);
  const [address, setAddress] = useState(user.address);
  const [diet, setDiet] = useState(user.diet);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [budget, setBudget] = useState(user.default_budget);
  const [saving, setSaving] = useState(false);

  const toggle = (a: string) =>
    setAllergens((p) => (p.includes(a) ? p.filter((x) => x !== a) : [...p, a]));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await apiFetch<{ user: UserProfile }>('/api/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          name,
          city,
          address: city === user.city ? address : undefined,
          diet,
          allergens,
          default_budget: budget,
        }),
      });
      onSaved(res.user);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl bg-[#131722] border border-slate-800 p-5 shadow-2xl">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-bold">Profile &amp; Safety Constraints</h2>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>
        <form onSubmit={save} className="space-y-3.5 text-sm">
          <div>
            <label className="text-xs text-slate-400">Name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-400">City</label>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs text-slate-400">Default Budget (₹)</label>
              <input
                type="number"
                min={50}
                max={50000}
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2"
              />
            </div>
          </div>
          <div>
            <label className="text-xs text-slate-400">Delivery Address</label>
            <input
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="text-xs text-slate-400">Diet</label>
            <div className="mt-1 grid grid-cols-4 gap-1.5">
              {DIETS.map((d) => (
                <button
                  type="button"
                  key={d.value}
                  onClick={() => setDiet(d.value)}
                  className={`py-1.5 text-xs font-semibold rounded-lg border ${
                    diet === d.value
                      ? 'bg-emerald-500/20 border-emerald-500/60 text-emerald-300'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="text-xs text-slate-400">Blocked Allergens</label>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {ALLERGENS.map((a) => (
                <button
                  type="button"
                  key={a}
                  onClick={() => toggle(a)}
                  className={`px-2.5 py-1 text-xs rounded-full border ${
                    allergens.includes(a)
                      ? 'bg-rose-500/20 border-rose-500/60 text-rose-300'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  {a.replace('_', ' ')}
                </button>
              ))}
            </div>
          </div>
          <button
            disabled={saving}
            className="w-full py-2.5 rounded-xl gradient-brand font-semibold text-white hover:opacity-95 disabled:opacity-50"
          >
            {saving ? 'Saving…' : 'Save Profile'}
          </button>
        </form>
      </div>
    </div>
  );
}

export function MCPConnectModal({ onClose }: { onClose: () => void }) {
  const [label, setLabel] = useState('claude-cursor');
  const [generated, setGenerated] = useState<{
    token: string;
    mcp_url: string;
    cursor_config: any;
    claude_desktop_hint: string;
  } | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const mint = async () => {
    setLoading(true);
    try {
      const res = await apiFetch('/api/tokens', {
        method: 'POST',
        body: JSON.stringify({ label, expires_days: 30 }),
      });
      setGenerated(res);
    } finally {
      setLoading(false);
    }
  };

  const copy = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopied(key);
    setTimeout(() => setCopied(null), 1500);
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-2xl bg-[#131722] border border-slate-800 p-5 shadow-2xl space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <KeyRound className="w-5 h-5 text-brand-400" />
            <h2 className="text-base font-bold">Connect External AI Assistant (MCP)</h2>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>
        <p className="text-xs text-slate-400 leading-relaxed">
          Generate a personal Bearer token to connect <strong>Claude Desktop</strong>, <strong>Cursor</strong>, or{' '}
          <strong>MCP Inspector</strong> to Twiggy&apos;s remote Streamable HTTP MCP server at{' '}
          <code className="text-brand-400">/mcp</code>.
        </p>

        {!generated ? (
          <div className="flex gap-2">
            <input
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              className="flex-1 rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 text-sm"
              placeholder="Token label"
            />
            <button
              onClick={mint}
              disabled={loading}
              className="px-4 py-2 rounded-xl gradient-brand text-sm font-semibold text-white"
            >
              {loading ? 'Generating…' : 'Generate Token'}
            </button>
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="rounded-xl bg-slate-900 border border-slate-700/80 p-3">
              <div className="flex items-center justify-between mb-1">
                <span className="font-semibold text-slate-300">MCP Endpoint URL</span>
                <button
                  onClick={() => copy(generated.mcp_url, 'url')}
                  className="flex items-center gap-1 text-brand-400 hover:underline"
                >
                  {copied === 'url' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />} Copy
                </button>
              </div>
              <code className="break-all text-emerald-300">{generated.mcp_url}</code>
            </div>

            <div className="rounded-xl bg-slate-900 border border-slate-700/80 p-3">
              <div className="flex items-center justify-between mb-1">
                <span className="font-semibold text-slate-300">Bearer Token (shown once!)</span>
                <button
                  onClick={() => copy(generated.token, 'tok')}
                  className="flex items-center gap-1 text-brand-400 hover:underline"
                >
                  {copied === 'tok' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />} Copy
                </button>
              </div>
              <code className="break-all text-amber-300">{generated.token}</code>
            </div>

            <div className="rounded-xl bg-slate-900 border border-slate-700/80 p-3">
              <div className="flex items-center justify-between mb-1">
                <span className="font-semibold text-slate-300">Cursor / MCP JSON Config</span>
                <button
                  onClick={() => copy(JSON.stringify(generated.cursor_config, null, 2), 'cfg')}
                  className="flex items-center gap-1 text-brand-400 hover:underline"
                >
                  {copied === 'cfg' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />} Copy
                </button>
              </div>
              <pre className="overflow-x-auto text-[11px] text-slate-300">
                {JSON.stringify(generated.cursor_config, null, 2)}
              </pre>
            </div>

            <div className="rounded-xl bg-slate-900 border border-slate-700/80 p-3">
              <div className="font-semibold text-slate-300 mb-1">Claude Desktop (mcp-remote)</div>
              <code className="break-all text-[11px] text-slate-300">{generated.claude_desktop_hint}</code>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
