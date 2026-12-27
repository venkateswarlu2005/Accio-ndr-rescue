import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import axios from 'axios';
import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  Headset,
  Languages,
  Package,
  RefreshCw,
  Search,
  ShieldAlert,
  Settings2,
  Truck,
  WalletCards,
  X,
} from 'lucide-react';

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000' });

type View = 'overview' | 'cases' | 'attention' | 'rescued' | 'brands';
type Notice = { kind: 'success' | 'error' | 'info'; text: string };
type Row = {
  id: string;
  awb: string;
  ndr_id: string;
  reason: string;
  status: string;
  language: string;
  city: string;
  customer_name: string;
  conversation_id: string | null;
  conversation_status: string;
  human_takeover: boolean;
  created_at: string;
};
type Detail = {
  shipment: { awb: string; reason: string; status: string; language: string; city: string };
  conversation: {
    id: string;
    status: string;
    human_takeover: boolean;
    messages: { sender: string; text: string; created_at: string }[];
  } | null;
  timeline: { type: string; description: string; created_at: string }[];
  operations: { type: string; status: string; created_at: string }[];
};

const labels: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Customer unavailable',
  ADDRESS_ISSUE: 'Address issue',
  COD_NOT_READY: 'COD not ready',
  CUSTOMER_REFUSED: 'Customer refused',
  FUTURE_DELIVERY_REQUESTED: 'Future delivery',
};

const viewTitles: Record<View, string> = {
  overview: 'NDR overview',
  cases: 'NDR cases',
  attention: 'Human queue',
  rescued: 'Rescued shipments',
  brands: 'Brand settings',
};

function App() {
  const [data, setData] = useState<any>(null);
  const [selected, setSelected] = useState<Row | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [query, setQuery] = useState('');
  const [reason, setReason] = useState('all');
  const [status, setStatus] = useState('all');
  const [language, setLanguage] = useState('all');
  const [date, setDate] = useState('');
  const [page, setPage] = useState(0);
  const [view, setView] = useState<View>('overview');
  const [tab, setTab] = useState('All cases');
  const [syncing, setSyncing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState('');

  const load = useCallback(async () => {
    try {
      const response = await api.get('/api/dashboard');
      setData(response.data);
      setLoadError('');
      return true;
    } catch {
      setLoadError('Could not load dashboard data. Check the backend connection and try again.');
      return false;
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    let active = true;
    api.get(`/api/shipments/${selected.id}`)
      .then((response) => { if (active) setDetail(response.data); })
      .catch(() => { if (active) setNotice({ kind: 'error', text: 'Could not load shipment details.' }); });
    return () => { active = false; };
  }, [selected]);

  const syncFromTms = async () => {
    if (syncing) return;
    setSyncing(true);
    setNotice({ kind: 'info', text: 'Starting TMS sync…' });
    try {
      const response = await api.post('/api/admin/poll');
      const jobId = response.data.id;
      if (!jobId) throw new Error('Sync job did not start.');
      for (let attempt = 0; attempt < 180; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const statusResponse = await api.get('/api/admin/poll/status');
        const job = statusResponse.data;
        if (job.id !== jobId) continue;
        if (job.status === 'succeeded') {
          const refreshed = await load();
          const result = job.result || {};
          setNotice({
            kind: refreshed ? 'success' : 'error',
            text: refreshed
              ? `Sync complete: ${result.fetched ?? 0} events checked, ${result.new ?? 0} new cases added.`
              : 'TMS sync completed, but dashboard data could not be refreshed.',
          });
          return;
        }
        if (job.status === 'failed') {
          throw new Error(job.error || 'The TMS sync failed.');
        }
        const seconds = job.started_at ? Math.max(1, Math.floor((Date.now() - Date.parse(job.started_at)) / 1000)) : attempt * 2;
        setNotice({ kind: 'info', text: `Syncing TMS events… ${seconds}s elapsed. The TMS rate limit can make a full sync take a little while.` });
      }
      throw new Error('TMS sync is still running. Wait a moment and refresh the dashboard.');
    } catch (error: any) {
      const detailText = error?.response?.data?.detail;
      setNotice({ kind: 'error', text: detailText || error?.message || 'TMS sync failed. Check the backend and TMS configuration.' });
    } finally {
      setSyncing(false);
    }
  };

  const refreshDashboard = async () => {
    if (refreshing) return;
    setRefreshing(true);
    setNotice({ kind: 'info', text: 'Refreshing dashboard data…' });
    const refreshed = await load();
    setNotice(refreshed
      ? { kind: 'success', text: 'Dashboard data refreshed.' }
      : { kind: 'error', text: 'Dashboard refresh failed. Check the backend connection and try again.' });
    setRefreshing(false);
  };

  const selectView = (nextView: View) => {
    setView(nextView);
    if (nextView === 'overview' || nextView === 'cases') setTab('All cases');
    if (nextView === 'attention') setTab('Needs attention');
    if (nextView === 'rescued') setTab('Rescued');
    if (nextView === 'overview') window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const rows: Row[] = data?.shipments || [];
  const filtered = useMemo(() => rows.filter((item) =>
    (item.awb.toLowerCase().includes(query.toLowerCase()) || item.reason.toLowerCase().includes(query.toLowerCase())) &&
    (reason === 'all' || item.reason === reason) &&
    (status === 'all' || item.conversation_status === status) &&
    (language === 'all' || item.language === language) &&
    (!date || item.created_at.slice(0, 10) === date) &&
    (tab === 'All cases' ||
      (tab === 'Needs attention' ? item.human_takeover :
        tab === 'Rescued' ? item.status === 'rescued' : item.status === 'rto_confirmed')),
  ), [rows, query, reason, status, language, date, tab]);

  useEffect(() => setPage(0), [query, reason, status, language, date, tab]);

  const act = async (path: string, body: any = {}) => {
    if (!selected?.conversation_id || busy) return;
    setBusy(true);
    try {
      await api.post(path, body);
      await load();
      const response = await api.get(`/api/shipments/${selected.id}`);
      setDetail(response.data);
      setNotice({ kind: 'success', text: 'Conversation updated.' });
    } catch (error: any) {
      const detailText = error?.response?.data?.detail;
      setNotice({ kind: 'error', text: detailText || 'The conversation action failed.' });
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    if (!reply.trim() || !selected?.conversation_id) return;
    await act(`/api/conversations/${selected.conversation_id}/manual-message`, { text: reply });
    setReply('');
  };

  const startCustomerConversation = async () => {
    if (!selected || busy) return;
    setBusy(true);
    try {
      const response = await api.post(`/api/shipments/${selected.id}/conversation`);
      setSelected({ ...selected, conversation_id: response.data.conversation_id, conversation_status: response.data.status || 'CONTACTED' });
      await load();
      setNotice({ kind: 'success', text: 'Customer conversation started. Open Customer view to continue the chat.' });
    } catch (error: any) {
      const detailText = error?.response?.data?.detail;
      setNotice({ kind: 'error', text: detailText || 'Could not start the customer conversation.' });
    } finally {
      setBusy(false);
    }
  };

  const m = data?.metrics || {};
  const title = viewTitles[view];

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Truck size={19} /></div>
          <div><b>dellivery</b><span>RESCUE OPS</span></div>
        </div>
        <div className="workspace">
          <div className="avatar">DL</div>
          <div><b>Last-mile operations</b><small>India pilot workspace</small></div>
          <span className="online" />
        </div>
        <nav aria-label="Operations navigation">
          <label>WORKSPACE</label>
          <button className={`nav ${view === 'overview' ? 'active' : ''}`} aria-current={view === 'overview' ? 'page' : undefined} onClick={() => selectView('overview')}>
            <Activity size={17} />Overview
          </button>
          <button className={`nav ${view === 'cases' ? 'active' : ''}`} aria-current={view === 'cases' ? 'page' : undefined} onClick={() => selectView('cases')}>
            <Package size={17} />NDR cases <span className="nav-count">{m.total_ndrs || 0}</span>
          </button>
          <button className={`nav ${view === 'attention' ? 'active' : ''}`} aria-current={view === 'attention' ? 'page' : undefined} onClick={() => selectView('attention')}>
            <Headset size={17} />Human queue <span className="nav-count">{m.human_pending || 0}</span>
          </button>
          <button className={`nav ${view === 'rescued' ? 'active' : ''}`} aria-current={view === 'rescued' ? 'page' : undefined} onClick={() => selectView('rescued')}>
            <CheckCircle2 size={17} />Rescued shipments <span className="nav-count">{m.rescued || 0}</span>
          </button>
          <label className="spaced">SYSTEM</label>
          <button className="nav" onClick={syncFromTms} disabled={syncing} aria-busy={syncing}>
            <RefreshCw size={17} className={syncing ? 'spin' : ''} />{syncing ? 'Syncing TMS…' : 'Sync TMS'}
          </button>
          <button className={`nav ${view === 'brands' ? 'active' : ''}`} aria-current={view === 'brands' ? 'page' : undefined} onClick={() => selectView('brands')}>
            <Settings2 size={17} />Brand settings
          </button>
        </nav>
        <div className="side-bottom"><div className="pilot-tag"><span />PILOT ENVIRONMENT</div><small>All times shown in IST</small></div>
      </aside>

      <main className="main">
        <header>
          <div className="crumb">Operations <span>/</span> <b>{title}</b></div>
          <div className="head-right">
            <span className="live"><i />System operational</span>
            <button className="icon-btn" aria-label="Open human queue" title="Open human queue" onClick={() => selectView('attention')}><ShieldAlert size={17} /></button>
            <div className="user" title="Operations user">RM</div>
          </div>
        </header>

        <div className="content">
          <div className="title-row">
            <div><div className="eyebrow">LAST-MILE RECOVERY</div><h1>{title}</h1><p>Monitor delivery exceptions and help customers get their orders.</p></div>
            <button className="outline" onClick={refreshDashboard} disabled={refreshing} aria-busy={refreshing}>
              <RefreshCw size={15} className={refreshing ? 'spin' : ''} />{refreshing ? 'Refreshing…' : 'Refresh data'}
            </button>
          </div>

          {notice && <div className={`notice ${notice.kind}`} role="status" aria-live="polite">
            <span>{notice.text}</span><button className="notice-close" aria-label="Dismiss message" onClick={() => setNotice(null)}><X size={15} /></button>
          </div>}
          {loadError && <div className="notice error" role="alert"><span>{loadError}</span><button className="outline" onClick={() => void load()}>Retry</button></div>}

          {view === 'brands' ? <BrandSettings onNotice={setNotice} /> : <>
          <section className="metric-grid">
            <Metric label="Total NDRs" value={m.total_ndrs ?? '—'} icon={<Package />} sub="Tracked in workspace" color="blue" />
            <Metric label="Customers contacted" value={m.contacted ?? '—'} icon={<Activity />} sub="Conversation started" color="violet" />
            <Metric label="Resolved" value={m.resolved ?? '—'} icon={<CheckCircle2 />} sub="Workflow completed" color="green" />
            <Metric label="Shipments rescued" value={m.rescued ?? '—'} icon={<Truck />} sub="Confirmed in TMS" color="teal" />
            <Metric label="Rescue rate" value={`${m.rescue_rate ?? 0}%`} icon={<ArrowUpRight />} sub="Rescued ÷ total NDRs" color="amber" />
            <Metric label="RTO confirmed" value={m.rto_confirmed ?? '—'} icon={<WalletCards />} sub="Customer confirmed return" color="rose" />
            <Metric label="Needs attention" value={m.human_pending ?? '—'} icon={<Headset />} sub="Awaiting operations" color="orange" />
            <Metric label="Est. freight avoided" value={`₹${(m.estimated_cost_avoided_inr || 0).toLocaleString('en-IN')}`} icon={<WalletCards />} sub="At ₹175 per rescued order" color="blue" />
            <Metric label="Median resolution" value={m.median_resolution_minutes == null ? '?' : `${m.median_resolution_minutes} min`} icon={<Clock3 />} sub="Resolved conversations" color="violet" />
            <Metric label="AI cost per rescue" value={m.ai_cost_per_rescue_inr == null ? '?' : `₹${Number(m.ai_cost_per_rescue_inr).toFixed(2)}`} icon={<WalletCards />} sub="Inference spend per rescued order" color="teal" />
          </section>

          <section className="table-card" aria-label="Shipment queue">
            <div className="table-head">
              <div><h2>{view === 'overview' ? 'Shipment queue' : title}</h2><p>Review customer conversations and delivery outcomes</p></div>
              <div className="table-controls">
                <div className="search"><Search size={15} /><input aria-label="Search shipments" placeholder="Search AWB or reason" value={query} onChange={(event) => setQuery(event.target.value)} /></div>
                <select aria-label="Filter by NDR reason" value={reason} onChange={(event) => setReason(event.target.value)}><option value="all">All NDR reasons</option>{Object.entries(labels).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select>
                <select aria-label="Filter by conversation status" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All statuses</option>{['NOT_CONTACTED', 'CONTACTED', 'COLLECTING_INFORMATION', 'RESOLVED', 'HUMAN_TAKEOVER', 'OPTED_OUT'].map((value) => <option key={value} value={value}>{value.replace(/_/g, ' ')}</option>)}</select>
                <select aria-label="Filter by language" value={language} onChange={(event) => setLanguage(event.target.value)}><option value="all">All languages</option><option value="en">English</option><option value="hi">Hindi</option><option value="hinglish">Hinglish</option><option value="ta">Tamil</option></select>
                <input aria-label="Filter by date" type="date" value={date} onChange={(event) => setDate(event.target.value)} />
              </div>
            </div>
            <div className="tabs">
              {['All cases', 'Needs attention', 'Rescued', 'RTO'].map((item) => <button key={item} className={tab === item ? 'selected' : ''} aria-pressed={tab === item} onClick={() => { setTab(item); setView(item === 'Needs attention' ? 'attention' : item === 'Rescued' ? 'rescued' : 'cases'); }}>{item}{item === 'Needs attention' && <em>{m.human_pending || 0}</em>}</button>)}
            </div>
            <div className="table-wrap">
              <table>
                <thead><tr><th>SHIPMENT</th><th>NDR REASON</th><th>LANGUAGE</th><th>CONVERSATION</th><th>OUTCOME</th><th>UPDATED</th><th><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{filtered.slice(page * 100, (page + 1) * 100).map((item) => <tr key={item.id} onClick={() => setSelected(item)} className={selected?.id === item.id ? 'row-active' : ''} tabIndex={0} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') setSelected(item); }}>
                  <td><b className="awb">{item.awb}</b><small>{item.city || 'India'} · {item.ndr_id}</small></td>
                  <td>{labels[item.reason] || item.reason}</td>
                  <td><span className="lang"><Languages size={13} />{item.language === 'ta' ? 'Tamil' : item.language === 'hi' ? 'Hindi' : item.language === 'hinglish' ? 'Hinglish' : 'English'}</span></td>
                  <td><Status value={item.conversation_status} /></td><td><Status value={item.status} /></td>
                  <td>{new Date(item.created_at).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })}</td>
                  <td><button className="more" aria-label={`Open ${item.awb} details`} onClick={(event) => { event.stopPropagation(); setSelected(item); }}>···</button></td>
                </tr>)}</tbody>
              </table>
              {filtered.length === 0 && <div className="empty">No shipments match these filters.</div>}
            </div>
            <footer>
              <span>Showing {filtered.length ? page * 100 + 1 : 0}–{Math.min((page + 1) * 100, filtered.length)} of {filtered.length} cases</span>
              <div className="pagination"><button className="outline" disabled={page === 0} onClick={() => setPage((value) => Math.max(0, value - 1))}>Previous</button><button className="outline" disabled={(page + 1) * 100 >= filtered.length} onClick={() => setPage((value) => value + 1)}>Next</button></div>
              <span>Live operational data · Updated automatically</span>
            </footer>
          </section>
          <div className="footnote"><ShieldAlert size={14} />A shipment counts as rescued only after a successful TMS write-back.</div>
          </>}
        </div>
      </main>

      {selected && <>
        <div className="scrim" onClick={() => setSelected(null)} />
        <aside className="drawer" aria-label={`Shipment details for ${selected.awb}`}>
          <div className="drawer-top"><div><div className="eyebrow">SHIPMENT DETAIL</div><h2>{selected.awb}</h2></div><button className="icon-btn" aria-label="Close shipment details" onClick={() => setSelected(null)}><X size={18} /></button></div>
          <div className="drawer-scroll">
            <div className="detail-status"><Status value={selected.status} /><span>{labels[selected.reason] || selected.reason}</span></div>
            {detail && !detail.conversation && <div className="start-card"><div><b>Customer not contacted</b><small>Start a localized conversation for this NDR.</small></div><button className="brand-save" disabled={busy} onClick={() => void startCustomerConversation()}>{busy ? 'Starting…' : 'Start conversation'}</button></div>}
            {detail?.conversation && <div className="chat-box">
              <div className="chat-header"><div className="customer-icon">{selected.customer_name?.slice(0, 1) || 'C'}</div><div><b>Customer conversation</b><small>{detail.conversation.status} · {selected.language.toUpperCase()}</small></div><button className="take" onClick={() => window.open(`/chat/${detail.conversation!.id}`, '_blank', 'noopener,noreferrer')}>Customer view</button><button className={detail.conversation.human_takeover ? 'take active' : 'take'} disabled={busy} onClick={() => act(`/api/conversations/${detail.conversation!.id}/takeover`, { enabled: !detail.conversation!.human_takeover })}>{detail.conversation.human_takeover ? 'Resume AI' : 'Take over'}</button></div>
              <div className="messages">{detail.conversation.messages.map((message, index) => <div className={`bubble-row ${message.sender === 'customer' ? 'left' : 'right'}`} key={`${message.created_at}-${index}`}><div className={`bubble ${message.sender}`}>{message.text}<small>{new Date(message.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</small></div></div>)}</div>
              {detail.conversation.human_takeover && <div className="reply"><input value={reply} onChange={(event) => setReply(event.target.value)} placeholder="Write a manual reply…" onKeyDown={(event) => { if (event.key === 'Enter') void send(); }} /><button disabled={busy || !reply.trim()} onClick={() => void send()}>Send</button></div>}
            </div>}
            <div className="section-head"><h3>TMS operations</h3><span>Audit trail</span></div>
            {detail?.operations?.length ? detail.operations.map((operation, index) => <div className="timeline" key={`${operation.created_at}-${index}`}><i className={operation.status === 'succeeded' ? 'good' : ''} /><div><b>{operation.type.replace(/_/g, ' ')}</b><small>{operation.status} · {new Date(operation.created_at).toLocaleString('en-IN')}</small></div></div>) : <div className="empty small-empty">No TMS write operations recorded.</div>}
            <div className="section-head"><h3>Shipment timeline</h3></div>
            {detail?.timeline?.map((event, index) => <div className="timeline" key={`${event.created_at}-${index}`}><i /><div><b>{event.description}</b><small>{new Date(event.created_at).toLocaleString('en-IN')}</small></div></div>)}
            <div className="help-card"><Clock3 size={16} /><div><b>Response target</b><small>Contact every NDR within 30 minutes</small></div></div>
          </div>
        </aside>
      </>}
    </div>
  );
}

type BrandPolicy = {
  brand_name: string;
  tone: 'warm' | 'professional' | 'concise';
  allowed_actions: string[];
  languages: string[];
  greetings: Record<string, string>;
};

const BRAND_ACTIONS = [
  ['reattempt', 'Schedule another delivery attempt'],
  ['address_update', 'Correct delivery address'],
  ['prepaid', 'Switch COD to prepaid'],
  ['rto', 'Confirm return to sender'],
  ['opt_out', 'Honor STOP opt-out'],
];
const BRAND_LANGUAGES = [['en', 'English'], ['hi', 'Hindi'], ['hinglish', 'Hinglish'], ['ta', 'Tamil']];

function BrandSettings({ onNotice }: { onNotice: (notice: Notice) => void }) {
  const [brands, setBrands] = useState<BrandPolicy[]>([]);
  const [selectedName, setSelectedName] = useState('');
  const [draft, setDraft] = useState<BrandPolicy | null>(null);
  const [newName, setNewName] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const reload = async (preferred?: string) => {
    setLoading(true);
    try {
      const response = await api.get('/api/admin/brands');
      const items: BrandPolicy[] = response.data.brands || [];
      setBrands(items);
      const nextName = preferred || selectedName || items[0]?.brand_name || '';
      setSelectedName(nextName);
      setDraft(items.find((item) => item.brand_name === nextName) || null);
    } catch {
      onNotice({ kind: 'error', text: 'Could not load brand settings.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { void reload(); }, []);

  const edit = (changes: Partial<BrandPolicy>) => setDraft((current) => current ? { ...current, ...changes } : current);
  const toggle = (field: 'allowed_actions' | 'languages', value: string) => {
    if (!draft || (field === 'allowed_actions' && value === 'opt_out')) return;
    const current = draft[field];
    edit({ [field]: current.includes(value) ? current.filter((item) => item !== value) : [...current, value] } as Partial<BrandPolicy>);
  };

  const save = async (name = selectedName, policy = draft) => {
    if (!name.trim() || !policy) return;
    setSaving(true);
    try {
      const response = await api.put(`/api/admin/brands/${encodeURIComponent(name.trim())}`, {
        tone: policy.tone,
        allowed_actions: policy.allowed_actions,
        languages: policy.languages,
        greetings: policy.greetings,
      });
      const saved: BrandPolicy = response.data;
      setBrands((items) => [...items.filter((item) => item.brand_name !== saved.brand_name), saved].sort((a, b) => a.brand_name.localeCompare(b.brand_name)));
      setSelectedName(saved.brand_name);
      setDraft(saved);
      setNewName('');
      onNotice({ kind: 'success', text: `Settings saved for ${saved.brand_name}.` });
    } catch (error: any) {
      const message = error?.response?.data?.detail;
      onNotice({ kind: 'error', text: message || 'Could not save brand settings.' });
    } finally {
      setSaving(false);
    }
  };

  const addBrand = async (event: FormEvent) => {
    event.preventDefault();
    const name = newName.trim();
    if (!name) return;
    const next: BrandPolicy = { brand_name: name, tone: 'warm', allowed_actions: ['reattempt', 'address_update', 'prepaid', 'rto', 'opt_out'], languages: ['en', 'hi', 'hinglish', 'ta'], greetings: {} };
    await save(name, next);
  };

  if (loading) return <div className="brand-panel"><p>Loading brand settings…</p></div>;
  return <section className="brand-panel">
    <div className="brand-panel-heading"><div><h2>Brand conversation policy</h2><p>Choose the actions and languages each brand can use. STOP opt-out remains enabled for every brand.</p></div>
      <form className="brand-create" onSubmit={addBrand}><input aria-label="New brand name" placeholder="Add a brand" value={newName} onChange={(event) => setNewName(event.target.value)} /><button className="outline" disabled={saving || !newName.trim()}>Add brand</button></form>
    </div>
    {brands.length === 0 ? <p>No brands loaded yet. Add a brand to create its policy.</p> : <>
      <label className="brand-select-label">Brand<select value={selectedName} onChange={(event) => { setSelectedName(event.target.value); setDraft(brands.find((item) => item.brand_name === event.target.value) || null); }}>
        {brands.map((brand) => <option key={brand.brand_name} value={brand.brand_name}>{brand.brand_name}</option>)}
      </select></label>
      {draft && <>
        <label className="brand-select-label">Conversation tone<select value={draft.tone} onChange={(event) => edit({ tone: event.target.value as BrandPolicy['tone'] })}>
          <option value="warm">Warm</option><option value="professional">Professional</option><option value="concise">Concise</option>
        </select></label>
        <div className="brand-options-grid">
          <div><h3>Allowed actions</h3>{BRAND_ACTIONS.map(([value, label]) => <label className="brand-check" key={value}><input type="checkbox" checked={value === 'opt_out' || draft.allowed_actions.includes(value)} disabled={value === 'opt_out'} onChange={() => toggle('allowed_actions', value)} />{label}</label>)}</div>
          <div><h3>Supported languages</h3>{BRAND_LANGUAGES.map(([value, label]) => <label className="brand-check" key={value}><input type="checkbox" checked={draft.languages.includes(value)} onChange={() => toggle('languages', value)} />{label}</label>)}</div>
        </div>
        <label className="brand-select-label">Custom greeting for {BRAND_LANGUAGES.find(([code]) => code === draft.languages[0])?.[1] || 'English'} (optional)
          <input value={draft.greetings[draft.languages[0] || 'en'] || ''} maxLength={120} placeholder="Use the default greeting" onChange={(event) => edit({ greetings: { ...draft.greetings, [draft.languages[0] || 'en']: event.target.value } })} />
        </label>
        <button className="brand-save" disabled={saving || draft.languages.length === 0} onClick={() => void save()}>{saving ? 'Saving…' : `Save ${draft.brand_name} settings`}</button>
      </>}
    </>}
  </section>;
}

function Metric({ label, value, icon, sub, color }: any) {
  return <div className="metric"><div className={`metric-icon ${color}`}>{icon}</div><div className="metric-label">{label}</div><strong>{value}</strong><small>{sub}</small></div>;
}

function Status({ value }: { value: string }) {
  const good = ['rescued', 'RESOLVED', 'succeeded'].includes(value);
  const warn = ['HUMAN_TAKEOVER', 'rto_confirmed', 'ACTION_PENDING'].includes(value);
  const text = value === 'NOT_CONTACTED' ? 'Not contacted' : value === 'rescued' ? 'Rescued' : value === 'rto_confirmed' ? 'RTO confirmed' : value.replace(/_/g, ' ').toLowerCase().replace(/^./, (character: string) => character.toUpperCase());
  return <span className={`status ${good ? 'good' : warn ? 'warn' : ''}`}><i />{text}</span>;
}

export default App;
