import { useState } from 'react';
import { ShieldCheck, Sparkles, UtensilsCrossed } from 'lucide-react';
import { ALLERGENS, apiFetch, CITIES, DIETS, setToken } from '../api';
import { UserProfile } from '../types';

interface Props {
  onAuthed: (user: UserProfile) => void;
}

export function AuthScreen({ onAuthed }: Props) {
  const [mode, setMode] = useState<'signup' | 'login'>('signup');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [city, setCity] = useState('Bengaluru');
  const [diet, setDiet] = useState<'veg' | 'jain' | 'eggetarian' | 'nonveg'>('veg');
  const [allergens, setAllergens] = useState<string[]>(['peanut']);
  const [budget, setBudget] = useState(500);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const payload =
        mode === 'login'
          ? { email, password }
          : { email, password, name: name || 'Foodie', city, diet, allergens, default_budget: budget };
      const res = await apiFetch<{ token: string; user: UserProfile }>(
        mode === 'login' ? '/api/auth/login' : '/api/auth/signup',
        { method: 'POST', body: JSON.stringify(payload) },
      );
      setToken(res.token);
      onAuthed(res.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleQuickGuest = async () => {
    setError('');
    setLoading(true);
    try {
      const res = await apiFetch<{ token: string; user: UserProfile }>('/api/eval/token', {
        method: 'POST',
        body: JSON.stringify({ diet, allergens, city, budget, name: name || 'Demo Guest' }),
      });
      setToken(res.token);
      onAuthed(res.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4 py-10 bg-[radial-gradient(ellipse_at_top,_rgba(255,107,43,0.16),_transparent_55%),#0b0e14]">
      <div className="w-full max-w-4xl grid md:grid-cols-2 gap-8 items-center">
        {/* Left Pitch */}
        <div className="space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-brand-500/15 border border-brand-500/30 text-brand-400 text-xs font-semibold">
            <Sparkles className="w-3.5 h-3.5" /> Powered by Remote MCP + Gemini
          </div>
          <div className="flex items-center gap-3">
            <div className="w-12 h-12 rounded-2xl gradient-brand flex items-center justify-center shadow-lg shadow-orange-500/25">
              <UtensilsCrossed className="w-6 h-6 text-white" />
            </div>
            <div>
              <h1 className="text-3xl font-extrabold tracking-tight">Twiggy Genie</h1>
              <p className="text-slate-400 text-sm">Order food from any AI assistant, safely, over MCP.</p>
            </div>
          </div>
          <div className="space-y-3 text-sm text-slate-300">
            <div className="flex items-start gap-3">
              <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
              <p>
                <span className="font-semibold text-white">Code-enforced safety:</span> blocks allergens, diet
                violations, closed kitchens, stale orders, and prompt-injected menus.
              </p>
            </div>
            <div className="flex items-start gap-3">
              <Sparkles className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <p>
                <span className="font-semibold text-white">Live MCP dogfooding:</span> Genie uses the exact same{' '}
                <code className="text-brand-400 bg-slate-800/80 px-1.5 py-0.5 rounded">/mcp</code> tools exposed to
                Claude Desktop &amp; Cursor.
              </p>
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3 pt-2 text-center">
            <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3">
              <div className="text-xl font-bold text-white">120</div>
              <div className="text-xs text-slate-400">Restaurants</div>
            </div>
            <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3">
              <div className="text-xl font-bold text-white">3,000</div>
              <div className="text-xs text-slate-400">Dishes</div>
            </div>
            <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3">
              <div className="text-xl font-bold text-white">6 Cities</div>
              <div className="text-xs text-slate-400">Live ETA</div>
            </div>
          </div>
        </div>

        {/* Right Card */}
        <div className="rounded-2xl bg-[#131722] border border-slate-800/90 p-6 shadow-2xl">
          <div className="flex gap-2 p-1 rounded-xl bg-slate-900/90 mb-5">
            <button
              type="button"
              onClick={() => setMode('signup')}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition ${
                mode === 'signup' ? 'bg-slate-800 text-white shadow' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Sign Up
            </button>
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`flex-1 py-2 text-sm font-semibold rounded-lg transition ${
                mode === 'login' ? 'bg-slate-800 text-white shadow' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Log In
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === 'signup' && (
              <div>
                <label className="text-xs text-slate-400 font-medium">Name</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Gaurav"
                  className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700/80 px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
                />
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-400 font-medium">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700/80 px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400 font-medium">Password</label>
                <input
                  type="password"
                  required
                  minLength={mode === 'signup' ? 6 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••"
                  className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700/80 px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
                />
              </div>
            </div>

            {mode === 'signup' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs text-slate-400 font-medium">City</label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700/80 px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-xs text-slate-400 font-medium">Budget (₹)</label>
                    <input
                      type="number"
                      min={50}
                      max={50000}
                      value={budget}
                      onChange={(e) => setBudget(Number(e.target.value))}
                      className="mt-1 w-full rounded-xl bg-slate-900 border border-slate-700/80 px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
                    />
                  </div>
                </div>
                <div>
                  <label className="text-xs text-slate-400 font-medium">Diet</label>
                  <div className="mt-1 grid grid-cols-4 gap-1.5">
                    {DIETS.map((d) => (
                      <button
                        key={d.value}
                        type="button"
                        onClick={() => setDiet(d.value)}
                        className={`py-1.5 text-xs font-semibold rounded-lg border transition ${
                          diet === d.value
                            ? 'bg-emerald-500/20 border-emerald-500/60 text-emerald-300'
                            : 'bg-slate-900 border-slate-700/70 text-slate-400'
                        }`}
                      >
                        {d.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="text-xs text-slate-400 font-medium">Allergens to Block</label>
                  <div className="mt-1 flex flex-wrap gap-1.5">
                    {ALLERGENS.map((a) => (
                      <button
                        key={a}
                        type="button"
                        onClick={() => toggleAllergen(a)}
                        className={`px-2.5 py-1 text-xs rounded-full border transition ${
                          allergens.includes(a)
                            ? 'bg-rose-500/20 border-rose-500/60 text-rose-300 font-medium'
                            : 'bg-slate-900 border-slate-700/70 text-slate-400'
                        }`}
                      >
                        {a.replace('_', ' ')}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {error && (
              <div className="rounded-xl bg-rose-500/15 border border-rose-500/40 px-3 py-2 text-xs text-rose-300">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-xl gradient-brand font-semibold text-sm text-white shadow-lg shadow-orange-500/20 hover:opacity-95 disabled:opacity-50 transition"
            >
              {loading ? 'Please wait…' : mode === 'signup' ? 'Create Account & Launch Genie' : 'Sign In'}
            </button>

            <div className="relative flex py-1 items-center">
              <div className="flex-grow border-t border-slate-800" />
              <span className="shrink mx-3 text-[11px] text-slate-500">OR</span>
              <div className="flex-grow border-t border-slate-800" />
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={handleQuickGuest}
              className="w-full py-2 rounded-xl bg-slate-800/80 hover:bg-slate-800 border border-slate-700/80 text-xs font-semibold text-slate-200 transition"
            >
              Try Instant Demo Guest ({diet}, {city}) →
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
