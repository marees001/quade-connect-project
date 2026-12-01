import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  ShieldAlert,
  Unlink,
} from 'lucide-react';
import { API_BASE, tokenManager } from '../lib/api';

interface CalendarConnectionItem {
  id: string;
  provider: 'google' | 'outlook';
  scopes: string[];
  include_project_name: boolean;
  include_client_name: boolean;
  connected_at: string | null;
  last_sync_at: string | null;
  token_expired: boolean;
}

interface CalendarStatusResponse {
  timezone: string;
  connections: CalendarConnectionItem[];
}

const COMMON_TIMEZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'Europe/London',
  'Europe/Berlin',
  'Asia/Kolkata',
  'Asia/Singapore',
  'Australia/Sydney',
];

async function calendarFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = tokenManager.get();
  const res = await fetch(`${API_BASE}/calendar${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json();
}

export default function CalendarIntegrationCard() {
  const [status, setStatus] = useState<CalendarStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const [includeProjectName, setIncludeProjectName] = useState(false);
  const [includeClientName, setIncludeClientName] = useState(false);
  const [timezone, setTimezone] = useState('UTC');

  const loadStatus = async () => {
    setLoading(true);
    try {
      const data = await calendarFetch<CalendarStatusResponse>('/status');
      setStatus(data);
      setTimezone(data.timezone || 'UTC');
      const primary = data.connections[0];
      if (primary) {
        setIncludeProjectName(primary.include_project_name);
        setIncludeClientName(primary.include_client_name);
      }
    } catch (err: any) {
      setToast({ type: 'error', message: err.message || 'Failed to load calendar status.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // Handle OAuth redirect return query parameters
    const params = new URLSearchParams(window.location.search);
    const calStatus = params.get('calendar_status');
    const provider = params.get('provider');
    const reason = params.get('reason');
    if (calStatus === 'connected') {
      setToast({
        type: 'success',
        message: `${provider === 'outlook' ? 'Outlook' : 'Google'} Calendar connected for one-way push sync.`,
      });
      params.delete('calendar_status');
      params.delete('provider');
      params.delete('reason');
      const next = params.toString();
      window.history.replaceState({}, '', `${window.location.pathname}${next ? `?${next}` : ''}`);
    } else if (calStatus === 'error') {
      setToast({
        type: 'error',
        message: `Calendar connection failed${reason ? `: ${reason}` : '.'}`,
      });
      params.delete('calendar_status');
      params.delete('provider');
      params.delete('reason');
      const next = params.toString();
      window.history.replaceState({}, '', `${window.location.pathname}${next ? `?${next}` : ''}`);
    }
    loadStatus();
  }, []);

  const handleConnect = async (provider: 'google' | 'outlook') => {
    setBusy(`connect_${provider}`);
    try {
      const data = await calendarFetch<{ auth_url: string }>(`/connect/${provider}`);
      window.location.href = data.auth_url;
    } catch (err: any) {
      setToast({ type: 'error', message: err.message || `Could not start ${provider} OAuth.` });
      setBusy(null);
    }
  };

  const handleDisconnect = async (provider?: 'google' | 'outlook') => {
    setBusy(`disconnect_${provider || 'all'}`);
    try {
      await calendarFetch('/disconnect', {
        method: 'POST',
        body: JSON.stringify(provider ? { provider } : {}),
      });
      setToast({ type: 'success', message: 'Calendar disconnected and stored tokens deleted.' });
      await loadStatus();
    } catch (err: any) {
      setToast({ type: 'error', message: err.message || 'Disconnect failed.' });
    } finally {
      setBusy(null);
    }
  };

  const handleSyncNow = async () => {
    setBusy('sync');
    try {
      await calendarFetch('/sync-now', { method: 'POST' });
      setToast({ type: 'success', message: 'One-way calendar push sync completed.' });
      await loadStatus();
    } catch (err: any) {
      setToast({ type: 'error', message: err.message || 'Sync failed.' });
    } finally {
      setBusy(null);
    }
  };

  const handleSavePreferences = async (
    nextProject = includeProjectName,
    nextClient = includeClientName,
    nextTz = timezone,
  ) => {
    setBusy('prefs');
    try {
      await calendarFetch('/preferences', {
        method: 'PATCH',
        body: JSON.stringify({
          include_project_name: nextProject,
          include_client_name: nextClient,
          timezone: nextTz,
        }),
      });
      setToast({ type: 'success', message: 'Calendar preferences saved.' });
      await loadStatus();
    } catch (err: any) {
      setToast({ type: 'error', message: err.message || 'Failed to save preferences.' });
    } finally {
      setBusy(null);
    }
  };

  const googleConn = status?.connections.find((c) => c.provider === 'google');
  const outlookConn = status?.connections.find((c) => c.provider === 'outlook');
  const hasAnyConnection = Boolean(googleConn || outlookConn);
  const anyExpired = Boolean(googleConn?.token_expired || outlookConn?.token_expired);

  return (
    <div className="bg-[#141520] border border-[#25273a] rounded-xl p-6 space-y-5 shadow-lg">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-[#1d2238] border border-[#36c9c0]/30 flex items-center justify-center">
            <Calendar className="w-5 h-5 text-[#36c9c0]" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-white">Calendar Plugins (One-Way Push)</h3>
            <p className="text-xs text-[#8c8d9e]">
              Push QUADE work order, QC review, and task due dates to your calendar. QUADE never reads your personal events.
            </p>
          </div>
        </div>

        {hasAnyConnection && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleSyncNow}
              disabled={busy !== null}
              className="px-3 py-1.5 rounded-lg bg-[#302044] hover:bg-[#3e2959] text-[#a98ae8] text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy === 'sync' ? 'animate-spin' : ''}`} />
              <span>Sync Now</span>
            </button>
            <button
              type="button"
              onClick={() => handleDisconnect()}
              disabled={busy !== null}
              className="px-3 py-1.5 rounded-lg bg-red-500/10 hover:bg-red-500/20 text-red-400 border border-red-500/30 text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <Unlink className="w-3.5 h-3.5" />
              <span>Disconnect All</span>
            </button>
          </div>
        )}
      </div>

      {toast && (
        <div
          className={`p-3 rounded-lg border text-xs flex items-center justify-between ${
            toast.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
              : 'bg-red-500/10 border-red-500/30 text-red-300'
          }`}
        >
          <span className="inline-flex items-center gap-2">
            {toast.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertTriangle className="w-4 h-4 shrink-0" />
            )}
            {toast.message}
          </span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="text-[11px] underline opacity-80 hover:opacity-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {anyExpired && (
        <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/40 text-amber-300 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span className="font-semibold">Reconnect your calendar.</span>
          <span className="text-amber-200/80">Your OAuth token expired or was revoked.</span>
        </div>
      )}

      {loading ? (
        <div className="text-xs text-[#8c8d9e] py-4">Loading calendar connection status...</div>
      ) : (
        <>
          {/* Provider Connection Rows */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Google Calendar */}
            <div className="p-4 rounded-xl bg-[#101116] border border-[#25273a] flex flex-col justify-between gap-3">
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-white">Google Calendar</span>
                  {googleConn ? (
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        googleConn.token_expired
                          ? 'bg-amber-500/20 text-amber-300'
                          : 'bg-emerald-500/20 text-emerald-300'
                      }`}
                    >
                      {googleConn.token_expired ? 'Expired' : 'Connected'}
                    </span>
                  ) : (
                    <span className="text-[10px] text-[#8c8d9e]">Not connected</span>
                  )}
                </div>
                <p className="text-[11px] text-[#8c8d9e] mt-1">Scope: calendar.events (push only)</p>
                {googleConn?.last_sync_at && (
                  <p className="text-[11px] text-[#8c8d9e] mt-1">
                    Last sync: {new Date(googleConn.last_sync_at).toLocaleString()}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {!googleConn || googleConn.token_expired ? (
                  <button
                    type="button"
                    onClick={() => handleConnect('google')}
                    disabled={busy !== null}
                    className="px-3 py-1.5 rounded-lg bg-[#36c9c0] hover:bg-[#2db3ab] text-[#101116] text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    <span>{googleConn?.token_expired ? 'Reconnect Google' : 'Connect Google'}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleDisconnect('google')}
                    disabled={busy !== null}
                    className="px-3 py-1.5 rounded-lg bg-[#1d1f2e] hover:bg-red-500/20 text-[#c5c6d6] hover:text-red-300 text-xs font-semibold"
                  >
                    Disconnect
                  </button>
                )}
              </div>
            </div>

            {/* Outlook Calendar */}
            <div className="p-4 rounded-xl bg-[#101116] border border-[#25273a] flex flex-col justify-between gap-3">
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-white">Microsoft Outlook</span>
                  {outlookConn ? (
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        outlookConn.token_expired
                          ? 'bg-amber-500/20 text-amber-300'
                          : 'bg-emerald-500/20 text-emerald-300'
                      }`}
                    >
                      {outlookConn.token_expired ? 'Expired' : 'Connected'}
                    </span>
                  ) : (
                    <span className="text-[10px] text-[#8c8d9e]">Not connected</span>
                  )}
                </div>
                <p className="text-[11px] text-[#8c8d9e] mt-1">Scope: Calendars.ReadWrite (push only)</p>
                {outlookConn?.last_sync_at && (
                  <p className="text-[11px] text-[#8c8d9e] mt-1">
                    Last sync: {new Date(outlookConn.last_sync_at).toLocaleString()}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {!outlookConn || outlookConn.token_expired ? (
                  <button
                    type="button"
                    onClick={() => handleConnect('outlook')}
                    disabled={busy !== null}
                    className="px-3 py-1.5 rounded-lg bg-[#a98ae8] hover:bg-[#9472db] text-[#101116] text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    <span>{outlookConn?.token_expired ? 'Reconnect Outlook' : 'Connect Outlook'}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleDisconnect('outlook')}
                    disabled={busy !== null}
                    className="px-3 py-1.5 rounded-lg bg-[#1d1f2e] hover:bg-red-500/20 text-[#c5c6d6] hover:text-red-300 text-xs font-semibold"
                  >
                    Disconnect
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Privacy & Timezone Settings */}
          <div className="p-4 rounded-xl bg-[#101116] border border-[#25273a] space-y-4">
            <h4 className="text-xs font-bold text-white uppercase tracking-wider">Event Title Privacy &amp; Timezone</h4>

            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={includeProjectName}
                onChange={(e) => {
                  const val = e.target.checked;
                  setIncludeProjectName(val);
                  handleSavePreferences(val, includeClientName, timezone);
                }}
                className="mt-0.5 rounded border-[#353852] bg-[#141520] text-[#36c9c0]"
              />
              <div>
                <div className="text-xs font-semibold text-white">Include project names in event titles</div>
                <div className="text-[11px] text-[#8c8d9e]">
                  Default off. When off, events appear as &ldquo;QUADE: Work Order due&rdquo;.
                </div>
              </div>
            </label>

            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={includeClientName}
                onChange={(e) => {
                  const val = e.target.checked;
                  setIncludeClientName(val);
                  handleSavePreferences(includeProjectName, val, timezone);
                }}
                className="mt-0.5 rounded border-[#353852] bg-[#141520] text-amber-400"
              />
              <div>
                <div className="text-xs font-semibold text-white inline-flex items-center gap-1.5">
                  <span>Include client names</span>
                  <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                    <ShieldAlert className="w-3 h-3" /> Privacy Warning
                  </span>
                </div>
                <div className="text-[11px] text-amber-200/80">
                  Default off. Enabling this exposes external client names on your third-party calendar.
                </div>
              </div>
            </label>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <label className="text-xs font-semibold text-[#c5c6d6]">Calendar Timezone:</label>
              <select
                value={timezone}
                onChange={(e) => {
                  const tz = e.target.value;
                  setTimezone(tz);
                  handleSavePreferences(includeProjectName, includeClientName, tz);
                }}
                className="bg-[#141520] border border-[#25273a] rounded-lg px-3 py-1.5 text-xs text-white"
              >
                {COMMON_TIMEZONES.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
