import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import { CheckCheck, ChevronLeft, Package, Send, ShieldCheck, Truck } from 'lucide-react';

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000' });
type Message = { sender: string; text: string; created_at: string };
type ChatData = {
  shipment: { awb: string; reason: string };
  conversation: { id: string; status: string; human_takeover: boolean; messages: Message[] } | null;
};

export default function CustomerChat() {
  const id = window.location.pathname.split('/').pop() || '';
  const [data, setData] = useState<ChatData | null>(null);
  const [text, setText] = useState('');
  const [typing, setTyping] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const response = await api.get(`/api/shipments/${id}`);
      setData(response.data);
      setError('');
    } catch {
      setError('This conversation could not be loaded.');
    }
  }, [id]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [load]);

  const send = async () => {
    if (!text.trim() || typing || !data?.conversation || data.conversation.human_takeover) return;
    const value = text.trim();
    setText('');
    setTyping(true);
    setError('');
    try {
      await api.post(`/api/eval/conversations/${data.conversation.id}/messages`, { text: value });
      await load();
    } catch (requestError: any) {
      setText(value);
      setError(requestError?.response?.data?.detail || 'Message could not be sent.');
    } finally {
      setTyping(false);
    }
  };

  if (!data) return <div className="customer-loading">{error || 'Loading conversation…'}</div>;
  const messages = data.conversation?.messages || [];
  const underHumanTakeover = Boolean(data.conversation?.human_takeover);
  const optedOut = data.conversation?.status === 'OPTED_OUT';

  return <main className="customer-page">
    <header className="customer-top"><button className="icon-btn" aria-label="Go back" onClick={() => history.back()}><ChevronLeft size={20} /></button><div className="customer-brand"><div className="customer-brand-mark"><Truck size={17} /></div><div><b>Dellivery support</b><small>Shipment {data.shipment.awb}</small></div></div></header>
    <div className="customer-tracking"><div className="tracking-icon"><Package size={17} /></div><div><b>Delivery support</b><small>{data.shipment.reason.replace(/_/g, ' ').toLowerCase()}</small></div><span className="secure"><ShieldCheck size={14} />Secure chat</span></div>
    <section className="customer-messages" aria-live="polite">{messages.map((message, index) => <div className={`bubble-row ${message.sender === 'customer' ? 'right' : 'left'}`} key={`${message.created_at}-${index}`}><div className={`bubble ${message.sender === 'customer' ? 'customer' : 'assistant'}`}>{message.text}<small>{new Date(message.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}{message.sender === 'customer' && <CheckCheck size={11} />}</small></div></div>)}{typing && <div className="typing" aria-label="Assistant is responding"><i /><i /><i /></div>}{error && <div className="chat-error" role="alert">{error}</div>}</section>
    {!data.conversation ? <div className="customer-handoff" role="status">This shipment does not have an active customer conversation.</div> : underHumanTakeover ? <div className="customer-handoff" role="status">An operations teammate has taken over this conversation. Replies from the team will appear here.</div> : optedOut ? <div className="customer-handoff" role="status">Messages are stopped because this conversation is opted out.</div> : <div className="customer-compose"><input aria-label="Message" value={text} onChange={(event) => setText(event.target.value)} placeholder="Type a message…" onKeyDown={(event) => { if (event.key === 'Enter') void send(); }} /><button aria-label="Send message" onClick={() => void send()} disabled={!text.trim() || typing}><Send size={17} /></button></div>}
    <footer className="customer-foot"><ShieldCheck size={13} />Dellivery customer support · Messages are handled in your preferred language</footer>
  </main>;
}
