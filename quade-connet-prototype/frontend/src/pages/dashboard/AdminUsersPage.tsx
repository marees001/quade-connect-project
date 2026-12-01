import React, { useState, useEffect, useCallback } from 'react';
import {
  UserPlus,
  Users,
  CheckCircle2,
  AlertCircle,
  X,
  RefreshCw,
  Shield,
} from 'lucide-react';
import {
  adminUsersAPI,
  type AdminEmployeeRecord,
} from '../../lib/api';

const ROLE_OPTIONS = [
  { value: 'pm', label: 'PM (Project Manager)', badgeColor: 'bg-indigo-500/20 text-indigo-300 border-indigo-500/30' },
  { value: 'engineer', label: 'Engineer', badgeColor: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30' },
  { value: 'qc', label: 'QC (Quality Control)', badgeColor: 'bg-purple-500/20 text-purple-300 border-purple-500/30' },
  { value: 'field', label: 'Field Installer', badgeColor: 'bg-amber-500/20 text-amber-300 border-amber-500/30' },
  { value: 'product_engineer', label: 'Product Engineer (Approver)', badgeColor: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' },
  { value: 'team_lead', label: 'Team Lead (Approver)', badgeColor: 'bg-teal-500/20 text-teal-300 border-teal-500/30' },
  { value: 'admin', label: 'Admin', badgeColor: 'bg-rose-500/20 text-rose-300 border-rose-500/30' },
];

function getRoleBadge(role: string) {
  const key = (role || '').toLowerCase();
  const found = ROLE_OPTIONS.find((r) => r.value === key);
  if (found) {
    return { label: found.value.toUpperCase(), className: found.badgeColor };
  }
  return {
    label: role.toUpperCase(),
    className: 'bg-[#302044] text-[#a98ae8] border-[#a98ae8]/30',
  };
}

interface AdminUsersPageProps {
  onEmployeeChange?: () => void;
}

export default function AdminUsersPage({ onEmployeeChange }: AdminUsersPageProps) {
  const [employees, setEmployees] = useState<AdminEmployeeRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [name, setName] = useState<string>('');
  const [email, setEmail] = useState<string>('');
  const [password, setPassword] = useState<string>('');
  const [phone, setPhone] = useState<string>('');
  const [role, setRole] = useState<string>('engineer');
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  };

  const loadEmployees = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await adminUsersAPI.list();
      setEmployees(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load employees.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEmployees();
  }, [loadEmployees]);

  const handleCreateEmployee = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!name.trim() || !email.trim() || password.length < 6) {
      setFormError('Name, valid email, and a password of at least 6 characters are required.');
      return;
    }

    setSubmitting(true);
    try {
      await adminUsersAPI.create({
        name: name.trim(),
        email: email.trim().toLowerCase(),
        password,
        role,
        phone: phone.trim() || undefined,
      });
      setIsModalOpen(false);
      setName('');
      setEmail('');
      setPassword('');
      setPhone('');
      setRole('engineer');
      showToast('Employee added successfully. They can now log in.');
      await loadEmployees();
      onEmployeeChange?.();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Failed to create employee.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (emp: AdminEmployeeRecord) => {
    setTogglingId(emp.id);
    setError(null);
    try {
      const updated = await adminUsersAPI.updateStatus(emp.id, !emp.is_active);
      setEmployees((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
      showToast(
        `${updated.name} (${updated.email}) is now ${updated.is_active ? 'Active' : 'Inactive'}.`
      );
      onEmployeeChange?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update employee status.');
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <div className="p-8 space-y-6 max-w-[1440px] w-full">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#242638] pb-4">
        <div>
          <div className="flex items-center gap-2 text-xs text-[#8c8d9e] mb-1">
            <Shield className="w-3.5 h-3.5 text-[#a98ae8]" />
            <span>Admin Governance</span>
            <span>/</span>
            <span className="text-[#f3f2f7] font-semibold">Team Management (Employees)</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            Internal Employees &amp; Team Roles
          </h1>
          <p className="text-xs text-[#8c8d9e] mt-1">
            Add and manage PMs, Engineers, QC Reviewers, Field Installers, Product Engineers, and Team Leads.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void loadEmployees()}
            className="px-3 py-2 rounded-[8px] bg-[#181820] hover:bg-[#25273a] border border-[#343440] text-xs text-[#f3f2f7] flex items-center gap-1.5 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setFormError(null);
              setIsModalOpen(true);
            }}
            className="px-4 py-2 rounded-[8px] bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold text-xs flex items-center gap-1.5 shadow-md shadow-[#a98ae8]/20 transition"
          >
            <UserPlus className="w-4 h-4" />
            <span>+ Add Employee</span>
          </button>
        </div>
      </div>

      {toast && (
        <div className="p-3.5 rounded-[10px] bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 text-xs flex items-center gap-2.5">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span className="font-semibold">{toast}</span>
        </div>
      )}

      {error && (
        <div className="p-3.5 rounded-[10px] bg-red-500/10 border border-red-500/30 text-red-300 text-xs flex items-center gap-2.5">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Employees Table */}
      <div className="bg-[#141520] border border-[#25273a] rounded-[12px] overflow-hidden shadow-lg">
        <div className="px-5 py-3.5 bg-[#181825] border-b border-[#25273a] flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-bold text-white">
            <Users className="w-4 h-4 text-[#a98ae8]" />
            <span>Organization Directory ({employees.length})</span>
          </div>
          <span className="text-[11px] text-[#8c8d9e]">
            Excludes external client accounts
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#11121b] text-[#8c8d9e] uppercase font-bold text-[10px] tracking-wider border-b border-[#25273a]">
              <tr>
                <th className="py-3 px-4">Name</th>
                <th className="py-3 px-4">Email</th>
                <th className="py-3 px-4">Role</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Joined Date</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1f2030]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-[#8c8d9e]">
                    Loading employees...
                  </td>
                </tr>
              ) : employees.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-[#8c8d9e]">
                    No internal employees found. Click <strong>+ Add Employee</strong> to create one.
                  </td>
                </tr>
              ) : (
                employees.map((emp) => {
                  const badge = getRoleBadge(emp.role);
                  const joined = emp.created_at
                    ? new Date(emp.created_at).toLocaleDateString('en-GB', {
                        day: '2-digit',
                        month: 'short',
                        year: 'numeric',
                      })
                    : '—';
                  return (
                    <tr key={emp.id} className="hover:bg-[#191a28] transition">
                      <td className="py-3.5 px-4 font-bold text-white">{emp.name}</td>
                      <td className="py-3.5 px-4 font-mono text-[#c5c6d6]">{emp.email}</td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        {emp.is_active ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[10px] font-bold">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                            Active
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-700/40 text-slate-400 border border-slate-600/40 text-[10px] font-bold">
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-500" />
                            Inactive
                          </span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-[#8c8d9e]">{joined}</td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                          type="button"
                          disabled={togglingId === emp.id}
                          onClick={() => void handleToggleStatus(emp)}
                          className={`px-3 py-1 rounded-[6px] text-[11px] font-bold transition ${
                            emp.is_active
                              ? 'bg-red-500/15 hover:bg-red-500/25 text-red-300 border border-red-500/30'
                              : 'bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30'
                          }`}
                        >
                          {togglingId === emp.id
                            ? 'Updating...'
                            : emp.is_active
                              ? 'Deactivate'
                              : 'Activate'}
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Add Employee Modal */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#a98ae8]/40 rounded-[14px] w-full max-w-md shadow-2xl overflow-hidden">
            <div className="px-6 py-4 bg-[#181825] border-b border-[#25273a] flex items-center justify-between">
              <div className="flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-[#a98ae8]" />
                <h3 className="text-sm font-bold text-white">Add Internal Employee</h3>
              </div>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleCreateEmployee(e)} className="p-6 space-y-3.5 text-xs">
              {formError && (
                <div className="p-3 rounded-[8px] bg-red-500/10 border border-red-500/30 text-red-300 flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>{formError}</span>
                </div>
              )}

              <div>
                <label className="block text-[#8c8d9e] mb-1 font-semibold">Full Name *</label>
                <input
                  required
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Elena Rostova"
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[#8c8d9e] mb-1 font-semibold">Work Email *</label>
                <input
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="elena@quade.io"
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[#8c8d9e] mb-1 font-semibold">
                  Initial Password * (min 6 chars)
                </label>
                <input
                  required
                  type="password"
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[#8c8d9e] mb-1 font-semibold">
                  Phone Number (Optional)
                </label>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+1 555 234 5678"
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[#8c8d9e] mb-1 font-semibold">Employee Role *</label>
                <select
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-white"
                >
                  {ROLE_OPTIONS.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#25273a]">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="px-3.5 py-2 rounded-[8px] bg-[#1e1e28] text-[#8c8d9e] hover:text-white"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 rounded-[8px] bg-[#a98ae8] hover:bg-[#b89dee] disabled:opacity-50 text-[#101116] font-extrabold"
                >
                  {submitting ? 'Creating...' : 'Create Employee'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
