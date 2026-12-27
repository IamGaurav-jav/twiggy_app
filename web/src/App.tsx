import { useEffect, useRef, useState } from 'react';
import {
  CloudSun,
  Flame,
  History,
  KeyRound,
  LogOut,
  Mic,
  MicOff,
  Minus,
  Plus,
  Send,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Trash2,
  UtensilsCrossed,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { apiFetch, getToken, setToken, streamChat } from './api';
import { AuthScreen } from './components/AuthScreen';
import { MCPConnectModal, ProfileModal } from './components/Modals';
import { LiveOrderTrackerCard, OrderPreviewCard, ToolTracePanel } from './components/OrderCards';
import { Cart, ChatMsg, OrderPreview, OrderRecord, SuggestionsData, ToolTraceEntry, UserProfile } from './types';

function renderRichText(text: string) {
  const lines = text.split('\n');
  return lines.map((line, i) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    const rendered = parts.map((p, j) => {
      if (p.startsWith('**') && p.endsWith('**')) {
        return <strong key={j} className="font-semibold text-white">{p.slice(2, -2)}</strong>;
      }
      if (p.startsWith('`') && p.endsWith('`')) {
        return (
          <code key={j} className="px-1 py-0.5 rounded bg-slate-800 text-brand-400 text-[12px]">
            {p.slice(1, -1)}
          </code>
        );
      }
      return <span key={j}>{p}</span>;
    });
    const isBullet = line.trim().startsWith('- ') || line.trim().startsWith('* ');
    return (
      <div key={i} className={`${isBullet ? 'pl-2' : ''} ${line.trim() === '' ? 'h-2' : ''}`}>
        {rendered}
      </div>
    );
  });
}

export default function App() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [booting, setBooting] = useState(true);
  const [cart, setCart] = useState<Cart>({
    empty: true,
    items: [],
    subtotal: 0,
    delivery_fee: 0,
    taxes: 0,
    total: 0,
  });
  const [suggestions, setSuggestions] = useState<SuggestionsData | null>(null);
  const [pastOrders, setPastOrders] = useState<OrderRecord[]>([]);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [activeTool, setActiveTool] = useState<string | null>(null);
  const [showProfile, setShowProfile] = useState(false);
  const [showMCP, setShowMCP] = useState(false);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [listening, setListening] = useState(false);
  const [mobileTab, setMobileTab] = useState<'chat' | 'cart' | 'info'>('chat');

  const bottomRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<any>(null);

  const refreshSideData = async () => {
    try {
      const [c, s, o] = await Promise.all([
        apiFetch<Cart>('/api/cart'),
        apiFetch<SuggestionsData>('/api/suggestions'),
        apiFetch<{ orders: OrderRecord[] }>('/api/orders?limit=6'),
      ]);
      setCart(c);
      setSuggestions(s);
      setPastOrders(o.orders || []);
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    const tok = getToken();
    if (!tok) {
      setBooting(false);
      return;
    }
    apiFetch<{ user: UserProfile }>('/api/profile')
      .then((res) => {
        setUser(res.user);
      })
      .catch(() => {
        setToken(null);
      })
      .finally(() => setBooting(false));
  }, []);

  useEffect(() => {
    if (user) refreshSideData();
  }, [user?.id, user?.city, user?.diet]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const speak = (text: string) => {
    if (!ttsEnabled || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const clean = text.replace(/[*`#]/g, '').replace(/₹/g, 'rupees ');
    const utter = new SpeechSynthesisUtterance(clean.slice(0, 320));
    utter.lang = 'en-IN';
    utter.rate = 1.02;
    window.speechSynthesis.speak(utter);
  };

  const toggleVoice = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      alert('Voice input requires a browser supporting Web Speech API (Chrome / Edge / Safari).');
      return;
    }
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const rec = new SR();
    rec.lang = 'en-IN';
    rec.interimResults = false;
    rec.onresult = (ev: any) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || '';
      if (transcript) {
        setInput(transcript);
        sendMessage(transcript);
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  const sendMessage = async (textOverride?: string, confirmAction?: boolean) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    setInput('');
    setMobileTab('chat');
    setSending(true);
    setActiveTool(null);

    const userMsg: ChatMsg = { id: `u_${Date.now()}`, role: 'user', content: text };
    const assistantId = `a_${Date.now()}`;
    const placeholder: ChatMsg = {
      id: assistantId,
      role: 'assistant',
      content: '',
      tool_trace: [],
      streaming: true,
    };
    setMessages((prev) => [...prev, userMsg, placeholder]);

    const liveTrace: ToolTraceEntry[] = [];
    let livePreview: OrderPreview | null = null;
    let liveOrder: OrderRecord | null = null;
    let accText = '';

    try {
      await streamChat(
        { message: text, conversation_id: conversationId, confirm_action: confirmAction ?? null },
        (ev) => {
          if (ev.type === 'conversation') {
            setConversationId(ev.conversation_id);
          } else if (ev.type === 'tool_start') {
            setActiveTool(ev.tool);
          } else if (ev.type === 'tool_result') {
            setActiveTool(null);
            liveTrace.push(ev);
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, tool_trace: [...liveTrace] } : m)),
            );
          } else if (ev.type === 'cart_updated' && ev.cart) {
            setCart(ev.cart);
          } else if (ev.type === 'preview_card' && ev.preview) {
            livePreview = ev.preview;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, preview: livePreview } : m)),
            );
          } else if (ev.type === 'order_placed' && ev.order) {
            liveOrder = ev.order;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, order: liveOrder } : m)),
            );
            refreshSideData();
          } else if (ev.type === 'text_delta') {
            accText += ev.text;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: accText } : m)),
            );
          } else if (ev.type === 'error') {
            accText = `⚠️ ${ev.message}`;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: accText, streaming: false } : m)),
            );
          } else if (ev.type === 'done') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: ev.content || accText,
                      tool_trace: ev.tool_trace || liveTrace,
                      preview: ev.preview ?? livePreview,
                      order: ev.order ?? liveOrder,
                      meta: ev.meta,
                      streaming: false,
                    }
                  : m,
              ),
            );
            if (ev.content) speak(ev.content);
          }
        },
      );
    } catch (err: any) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, content: `⚠️ ${err.message || 'Connection error'}`, streaming: false }
            : m,
        ),
      );
    } finally {
      setSending(false);
      setActiveTool(null);
    }
  };

  const handleDirectPreview = async () => {
    try {
      const prev = await apiFetch<OrderPreview>('/api/orders/preview', { method: 'POST', body: '{}' });
      setMessages((m) => [
        ...m,
        {
          id: `prev_${Date.now()}`,
          role: 'assistant',
          content: `Here is your order preview from **${prev.restaurant.name}**. Please confirm to place it.`,
          preview: prev,
        },
      ]);
      setMobileTab('chat');
    } catch (err: any) {
      setMessages((m) => [
        ...m,
        { id: `err_${Date.now()}`, role: 'assistant', content: `⚠️ ${err.message}` },
      ]);
    }
  };

  const handleConfirmPreview = async (preview: OrderPreview, confirmHighValue: boolean) => {
    try {
      const res = await apiFetch<{ order: OrderRecord }>('/api/orders', {
        method: 'POST',
        body: JSON.stringify({
          confirmation_id: preview.confirmation_id,
          confirm_high_value: confirmHighValue,
        }),
      });
      setMessages((m) => [
        ...m,
        {
          id: `ord_${Date.now()}`,
          role: 'assistant',
          content: `Order **${res.order.order_id}** placed with **${res.order.restaurant_name}**! Live tracking is active below.`,
          order: res.order,
        },
      ]);
      refreshSideData();
    } catch (err: any) {
      setMessages((m) => [
        ...m,
        { id: `err_${Date.now()}`, role: 'assistant', content: `⚠️ ${err.message}` },
      ]);
    }
  };

  const updateCartQty = async (dishId: string, qty: number) => {
    try {
      const res = await apiFetch<{ cart: Cart }>(`/api/cart/items/${dishId}`, {
        method: 'PATCH',
        body: JSON.stringify({ quantity: qty }),
      });
      setCart(res.cart);
    } catch {
      // ignore
    }
  };

  const clearCart = async () => {
    const res = await apiFetch<{ cart: Cart }>('/api/cart', { method: 'DELETE' });
    setCart(res.cart);
  };

  const handleLogout = async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch {
      // ignore
    }
    setToken(null);
    setUser(null);
    setMessages([]);
    setConversationId(null);
  };

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#0b0e14] text-slate-400 text-sm">
        Loading Twiggy Genie…
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthed={(u) => setUser(u)} />;
  }

  const budgetPct = Math.min(100, Math.round(((cart.total || 0) / (user.default_budget || 500)) * 100));

  return (
    <div className="h-screen flex flex-col bg-[#0b0e14] text-slate-100 overflow-hidden">
      {/* Mobile Tab Header */}
      <div className="lg:hidden flex items-center justify-between px-4 py-2.5 border-b border-slate-800 bg-[#10141e]">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg gradient-brand flex items-center justify-center">
            <UtensilsCrossed className="w-4 h-4 text-white" />
          </div>
          <span className="font-bold text-sm">Twiggy Genie</span>
        </div>
        <div className="flex gap-1 text-xs">
          {(['info', 'chat', 'cart'] as const).map((tab) => (
            <button
              key={tab}
              onClick={() => setMobileTab(tab)}
              className={`px-2.5 py-1 rounded-lg capitalize font-medium ${
                mobileTab === tab ? 'bg-brand-500 text-white' : 'text-slate-400'
              }`}
            >
              {tab === 'cart' ? `Cart (${cart.items.reduce((s, i) => s + i.quantity, 0)})` : tab}
            </button>
          ))}
        </div>
      </div>

      {/* Main 3-Column Layout */}
      <div className="flex-1 flex min-h-0">
        {/* LEFT SIDEBAR */}
        <aside
          className={`${
            mobileTab === 'info' ? 'flex' : 'hidden'
          } lg:flex w-full lg:w-[280px] shrink-0 flex-col border-r border-slate-800/90 bg-[#0f131c] p-4 gap-4 overflow-y-auto`}
        >
          <div className="hidden lg:flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl gradient-brand flex items-center justify-center shadow-lg shadow-orange-500/20">
                <UtensilsCrossed className="w-4.5 h-4.5 text-white" />
              </div>
              <div>
                <div className="font-extrabold text-sm leading-tight">Twiggy Genie</div>
                <div className="text-[11px] text-emerald-400 flex items-center gap-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                  MCP Connected
                </div>
              </div>
            </div>
            <button
              onClick={() => {
                setMessages([]);
                setConversationId(null);
              }}
              className="text-[11px] px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 font-medium"
            >
              + New
            </button>
          </div>

          {/* Profile Card */}
          <div className="rounded-2xl bg-[#151a27] border border-slate-800 p-3.5 space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-bold text-sm">{user.name}</div>
                <div className="text-[11px] text-slate-400">
                  {user.city} · Budget ₹{user.default_budget}
                </div>
              </div>
              <button
                onClick={() => setShowProfile(true)}
                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                title="Edit Profile"
              >
                <Settings className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 uppercase">
                {user.diet}
              </span>
              {user.allergens.map((a) => (
                <span
                  key={a}
                  className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-rose-500/15 border border-rose-500/40 text-rose-300"
                >
                  No {a.replace('_', ' ')}
                </span>
              ))}
            </div>
          </div>

          {/* Time of Day & Weather (Bonus) */}
          {suggestions && (
            <div className="rounded-2xl bg-[#151a27] border border-slate-800 p-3.5 space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold text-amber-300">
                <span className="flex items-center gap-1.5">
                  <CloudSun className="w-4 h-4" /> {suggestions.time_slot.label}
                </span>
                <span className="text-slate-300 tabular-nums">{suggestions.weather.temp_c}°C</span>
              </div>
              <div className="text-[11px] text-slate-400">{suggestions.weather.suggestion}</div>
              <button
                onClick={() => sendMessage(suggestions.time_slot.prompt)}
                className="w-full text-left text-[11px] px-2.5 py-1.5 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700/70 text-slate-200 transition"
              >
                ✨ {suggestions.time_slot.prompt}
              </button>
            </div>
          )}

          {/* Preference Memory (G2) */}
          {suggestions && suggestions.usuals.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-slate-400 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-brand-400" /> Your Usual
              </div>
              {suggestions.usuals.map((u) => (
                <button
                  key={u.dish_id}
                  onClick={() => sendMessage(u.prompt)}
                  className="w-full text-left rounded-xl bg-[#151a27] hover:bg-slate-800/80 border border-slate-800 px-3 py-2 text-xs transition"
                >
                  <div className="font-semibold text-slate-200 truncate">{u.dish_name}</div>
                  <div className="text-[11px] text-slate-400">
                    {u.restaurant_name} · ₹{u.price} ({u.times_ordered}×)
                  </div>
                </button>
              ))}
            </div>
          )}

          {/* Recent Orders */}
          {pastOrders.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-slate-400 flex items-center gap-1.5">
                <History className="w-3.5 h-3.5" /> Recent Orders
              </div>
              {pastOrders.slice(0, 4).map((o) => (
                <button
                  key={o.order_id}
                  onClick={() => {
                    setMessages((prev) => [
                      ...prev,
                      {
                        id: `trk_${Date.now()}`,
                        role: 'assistant',
                        content: `Live status for **${o.order_id}** from ${o.restaurant_name}:`,
                        order: o,
                      },
                    ]);
                    setMobileTab('chat');
                  }}
                  className="w-full text-left rounded-xl bg-[#151a27] hover:bg-slate-800/80 border border-slate-800 px-3 py-2 text-xs"
                >
                  <div className="flex justify-between items-center gap-2">
                    <span className="font-semibold text-slate-200 truncate">{o.restaurant_name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300 shrink-0">
                      {o.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {o.order_id} · ₹{o.total}
                  </div>
                </button>
              ))}
            </div>
          )}

          <div className="mt-auto space-y-2 pt-2 border-t border-slate-800/80">
            <button
              onClick={() => setShowMCP(true)}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-brand-500/15 hover:bg-brand-500/25 border border-brand-500/40 text-brand-400 text-xs font-semibold transition"
            >
              <KeyRound className="w-3.5 h-3.5" /> Connect Claude / Cursor (MCP)
            </button>
            <button
              onClick={handleLogout}
              className="w-full flex items-center justify-center gap-2 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-400 text-xs font-medium"
            >
              <LogOut className="w-3.5 h-3.5" /> Sign Out
            </button>
          </div>
        </aside>

        {/* CENTER CHAT */}
        <main
          className={`${
            mobileTab === 'chat' ? 'flex' : 'hidden'
          } lg:flex flex-1 flex-col min-w-0 bg-[#0b0e14]`}
        >
          <div className="flex-1 overflow-y-auto px-4 sm:px-8 py-6">
            <div className="max-w-3xl mx-auto space-y-5">
              {messages.length === 0 ? (
                <div className="py-10 text-center space-y-6">
                  <div className="w-16 h-16 mx-auto rounded-2xl gradient-brand flex items-center justify-center shadow-xl shadow-orange-500/20">
                    <Sparkles className="w-8 h-8 text-white" />
                  </div>
                  <div className="space-y-2">
                    <h2 className="text-2xl font-extrabold tracking-tight">
                      Hey {user.name}, what are you craving?
                    </h2>
                    <p className="text-sm text-slate-400 max-w-md mx-auto">
                      Talk in English or <strong>Hinglish</strong> — or tap the mic to order by voice. Every item is
                      checked against your <strong className="text-emerald-300">{user.diet}</strong> diet and allergen
                      guards in code.
                    </p>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-2.5 text-left max-w-xl mx-auto">
                    {(
                      suggestions?.quick_prompts || [
                        'Order something spicy under ₹300 that arrives in 30 minutes',
                        'Kuch spicy veg lao 300 ke andar, no peanuts',
                        'Show me top-rated restaurants near me',
                        'Order 10 paneer biryanis for the office',
                      ]
                    ).map((prompt, i) => (
                      <button
                        key={i}
                        onClick={() => sendMessage(prompt)}
                        className="rounded-xl bg-[#131722] hover:bg-[#191f2e] border border-slate-800 px-3.5 py-3 text-xs text-slate-200 transition text-left"
                      >
                        <span className="text-brand-400 mr-1.5">→</span>
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m) => (
                  <div
                    key={m.id}
                    className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
                  >
                    <div className={`max-w-[90%] sm:max-w-[82%] ${m.role === 'user' ? '' : 'w-full'}`}>
                      {m.role === 'assistant' && m.tool_trace && <ToolTracePanel trace={m.tool_trace} />}
                      <div
                        className={`rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                          m.role === 'user'
                            ? 'gradient-brand text-white font-medium shadow-md shadow-orange-500/15'
                            : 'bg-[#131722] border border-slate-800/90 text-slate-200'
                        }`}
                      >
                        {m.content ? (
                          <div className="space-y-0.5">{renderRichText(m.content)}</div>
                        ) : m.streaming ? (
                          <span className="text-slate-400 text-xs flex items-center gap-2">
                            <span className="w-2 h-2 rounded-full bg-brand-400 animate-ping" />
                            {activeTool ? `Calling MCP tool: ${activeTool}…` : 'Genie is thinking…'}
                          </span>
                        ) : null}
                        {m.preview && (
                          <OrderPreviewCard
                            preview={m.preview}
                            onConfirm={(hv) => handleConfirmPreview(m.preview!, hv)}
                            onCancel={() => sendMessage('Cancel this preview')}
                          />
                        )}
                        {m.order && <LiveOrderTrackerCard initialOrder={m.order} />}
                      </div>
                    </div>
                  </div>
                ))
              )}
              <div ref={bottomRef} />
            </div>
          </div>

          {/* Composer */}
          <div className="border-t border-slate-800/90 bg-[#0f131c] px-4 py-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendMessage();
              }}
              className="max-w-3xl mx-auto flex items-center gap-2"
            >
              <button
                type="button"
                onClick={() => setTtsEnabled((v) => !v)}
                className={`p-2.5 rounded-xl border transition ${
                  ttsEnabled
                    ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300'
                    : 'bg-slate-900 border-slate-700/80 text-slate-400 hover:text-white'
                }`}
                title="Toggle spoken replies (TTS)"
              >
                {ttsEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={toggleVoice}
                className={`p-2.5 rounded-xl border transition ${
                  listening
                    ? 'bg-rose-500/25 border-rose-500 text-rose-300 animate-pulse'
                    : 'bg-slate-900 border-slate-700/80 text-slate-400 hover:text-white'
                }`}
                title="Voice order (Speech-to-Text)"
              >
                {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
              </button>
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder='Ask Genie… e.g. "kuch spicy veg under 300" or "make it two"'
                className="flex-1 rounded-xl bg-slate-900 border border-slate-700/80 px-4 py-2.5 text-sm focus:outline-none focus:border-brand-500 placeholder:text-slate-500"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="px-4 py-2.5 rounded-xl gradient-brand text-white font-semibold text-sm hover:opacity-95 disabled:opacity-40 transition flex items-center gap-1.5"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </div>
        </main>

        {/* RIGHT LIVE CART PANEL */}
        <aside
          className={`${
            mobileTab === 'cart' ? 'flex' : 'hidden'
          } lg:flex w-full lg:w-[310px] shrink-0 flex-col border-l border-slate-800/90 bg-[#0f131c] p-4 gap-4 overflow-y-auto`}
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-bold text-sm">
              <ShoppingBag className="w-4 h-4 text-brand-400" />
              Live Cart
            </div>
            {!cart.empty && (
              <button
                onClick={clearCart}
                className="text-[11px] text-slate-400 hover:text-rose-400 flex items-center gap-1"
              >
                <Trash2 className="w-3 h-3" /> Clear
              </button>
            )}
          </div>

          {cart.empty ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center text-slate-500 px-4 gap-2">
              <ShoppingBag className="w-10 h-10 opacity-30" />
              <div className="text-xs font-medium">Your cart is empty</div>
              <div className="text-[11px]">Ask Genie to find safe dishes and add them here in real time.</div>
            </div>
          ) : (
            <>
              {cart.restaurant && (
                <div className="rounded-xl bg-[#151a27] border border-slate-800 p-3">
                  <div className="font-bold text-xs text-white">{cart.restaurant.name}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {cart.restaurant.cuisine} · ~{cart.eta_minutes} min ETA
                  </div>
                </div>
              )}

              <div className="space-y-2.5 flex-1">
                {cart.items.map((it) => (
                  <div
                    key={it.dish_id}
                    className="rounded-xl bg-[#151a27] border border-slate-800 p-3 space-y-2"
                  >
                    <div className="flex justify-between gap-2">
                      <div>
                        <div className="text-xs font-semibold text-white">{it.name}</div>
                        <div className="flex items-center gap-1.5 mt-1 text-[10px]">
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300 uppercase">
                            {it.jain_friendly ? 'Jain' : it.veg_type}
                          </span>
                          <span className="flex items-center gap-0.5 text-amber-300">
                            <Flame className="w-3 h-3" /> {it.spice_level}/5
                          </span>
                          <span className="flex items-center gap-0.5 text-emerald-400">
                            <ShieldCheck className="w-3 h-3" /> Safe
                          </span>
                        </div>
                      </div>
                      <div className="text-xs font-bold tabular-nums text-white">₹{it.line_total}</div>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] text-slate-500">₹{it.unit_price} each</span>
                      <div className="flex items-center gap-1.5 bg-slate-900 rounded-lg border border-slate-700/80 px-1 py-0.5">
                        <button
                          onClick={() => updateCartQty(it.dish_id, it.quantity - 1)}
                          className="p-0.5 text-slate-300 hover:text-white"
                        >
                          <Minus className="w-3 h-3" />
                        </button>
                        <span className="text-xs font-bold w-5 text-center tabular-nums">{it.quantity}</span>
                        <button
                          onClick={() => updateCartQty(it.dish_id, it.quantity + 1)}
                          className="p-0.5 text-slate-300 hover:text-white"
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Budget Meter */}
              <div className="rounded-xl bg-[#151a27] border border-slate-800 p-3 space-y-1.5">
                <div className="flex justify-between text-[11px]">
                  <span className="text-slate-400">Budget ₹{user.default_budget}</span>
                  <span className={cart.over_budget ? 'text-amber-300 font-semibold' : 'text-emerald-300'}>
                    {cart.over_budget ? `+₹${cart.budget_delta} over` : `${budgetPct}% used`}
                  </span>
                </div>
                <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      cart.requires_high_value_confirm
                        ? 'bg-rose-500'
                        : cart.over_budget
                        ? 'bg-amber-400'
                        : 'bg-emerald-400'
                    }`}
                    style={{ width: `${budgetPct}%` }}
                  />
                </div>
                {cart.requires_high_value_confirm && (
                  <div className="text-[10px] text-rose-300 pt-0.5">
                    Exceeds ₹2,000 — requires second confirmation.
                  </div>
                )}
              </div>

              {/* Totals */}
              <div className="space-y-1 text-xs border-t border-slate-800 pt-3 text-slate-400">
                <div className="flex justify-between">
                  <span>Subtotal</span>
                  <span>₹{cart.subtotal}</span>
                </div>
                <div className="flex justify-between">
                  <span>Delivery (free ≥ ₹499)</span>
                  <span>{cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee}`}</span>
                </div>
                <div className="flex justify-between">
                  <span>GST (5%)</span>
                  <span>₹{cart.taxes}</span>
                </div>
                <div className="flex justify-between text-sm font-bold text-white pt-1">
                  <span>Total</span>
                  <span className="tabular-nums">₹{cart.total}</span>
                </div>
              </div>

              <button
                onClick={handleDirectPreview}
                className="w-full py-2.5 rounded-xl gradient-brand text-white text-xs font-bold shadow-lg shadow-orange-500/20 hover:opacity-95 transition"
              >
                Preview &amp; Order (₹{cart.total})
              </button>
            </>
          )}
        </aside>
      </div>

      {showProfile && (
        <ProfileModal
          user={user}
          onClose={() => setShowProfile(false)}
          onSaved={(u) => {
            setUser(u);
            refreshSideData();
          }}
        />
      )}
      {showMCP && <MCPConnectModal onClose={() => setShowMCP(false)} />}
    </div>
  );
}
