import React from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  ShieldCheck,
  Server,
  Layers,
  Sparkles,
  ArrowRight,
  CheckCircle2,
  Lock,
  Cpu,
  Users,
  BarChart3,
  ChevronRight,
  Database,
  Workflow
} from 'lucide-react';

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 selection:bg-indigo-500 selection:text-white relative overflow-hidden">
      {/* Background Glow Orbs */}
      <div className="absolute top-[-10rem] left-1/2 -translate-x-1/2 w-[45rem] h-[30rem] bg-indigo-600/20 blur-[130px] rounded-full pointer-events-none" />
      <div className="absolute top-[25rem] -left-32 w-[35rem] h-[30rem] bg-violet-600/15 blur-[140px] rounded-full pointer-events-none" />
      <div className="absolute top-[45rem] -right-32 w-[30rem] h-[30rem] bg-fuchsia-600/10 blur-[140px] rounded-full pointer-events-none" />

      {/* Navigation */}
      <nav className="sticky top-0 z-50 backdrop-blur-xl bg-slate-950/70 border-b border-white/[0.08]">
        <div className="max-w-7xl mx-auto px-6 h-20 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-500 flex items-center justify-center shadow-lg shadow-indigo-500/30 ring-1 ring-white/20">
              <Layers className="w-5 h-5 text-white" />
            </div>
            <div>
              <span className="font-extrabold text-xl tracking-tight text-white flex items-center gap-1.5">
                QUADE <span className="text-transparent bg-clip-text bg-gradient-to-r from-indigo-400 to-violet-400">CONNECT</span>
              </span>
              <span className="text-[10px] tracking-widest text-slate-400 uppercase font-semibold block -mt-1">
                Enterprise Sovereign OS
              </span>
            </div>
          </div>

          <div className="hidden md:flex items-center gap-8 text-sm font-medium text-slate-300">
            <a href="#features" className="hover:text-white transition-colors">Features</a>
            <a href="#architecture" className="hover:text-white transition-colors">Architecture</a>
            <a href="#security" className="hover:text-white transition-colors">Security & Sovereignty</a>
            <a href="#roadmap" className="hover:text-white transition-colors">Roadmap</a>
          </div>

          <div className="flex items-center gap-4">
            <Link
              to="/auth/login"
              className="text-sm font-semibold text-slate-300 hover:text-white px-4 py-2 rounded-lg hover:bg-white/5 transition-colors"
            >
              Sign In
            </Link>
            <Link
              to="/auth/register"
              className="btn-primary text-sm flex items-center gap-2 group shadow-indigo-500/25"
            >
              <span>Get Started</span>
              <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
            </Link>
          </div>
        </div>
      </nav>

      {/* Hero Section */}
      <section className="relative pt-24 pb-20 px-6 max-w-7xl mx-auto text-center">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6 }}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-full glass border border-indigo-500/30 text-indigo-300 text-xs font-semibold mb-8 tracking-wide shadow-inner shadow-indigo-500/20"
        >
          <Sparkles className="w-4 h-4 text-indigo-400" />
          <span>PHASE 1 CORE FOUNDATION &bull; 100% LOCAL-FIRST ARCHITECTURE</span>
        </motion.div>

        <motion.h1
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.1 }}
          className="text-5xl sm:text-7xl font-black tracking-tight text-white max-w-5xl mx-auto leading-[1.1]"
        >
          Unify Your Work.{' '}
          <span className="text-transparent bg-clip-text bg-gradient-to-r from-indigo-400 via-violet-300 to-purple-400">
            Own Your Data.
          </span>
        </motion.h1>

        <motion.p
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.2 }}
          className="mt-6 text-lg sm:text-xl text-slate-400 max-w-3xl mx-auto font-normal leading-relaxed text-balance"
        >
          The next-generation open-source enterprise work platform. High-performance Monday.com-grade dynamic boards, 
          strict Redis-backed OTP auth, role-segregated governance, and zero per-seat licensing traps.
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.3 }}
          className="mt-10 flex flex-col sm:flex-row items-center justify-center gap-4"
        >
          <Link
            to="/auth/register"
            className="w-full sm:w-auto px-8 py-4 rounded-xl font-bold bg-gradient-to-r from-indigo-600 via-indigo-500 to-violet-600 hover:from-indigo-500 hover:to-violet-500 text-white shadow-xl shadow-indigo-500/30 flex items-center justify-center gap-3 transition-all hover:scale-[1.02] active:scale-[0.98]"
          >
            <span>Create Production Workspace</span>
            <ArrowRight className="w-5 h-5" />
          </Link>
          <Link
            to="/auth/login"
            className="w-full sm:w-auto px-8 py-4 rounded-xl font-semibold glass border border-white/10 hover:border-white/20 text-slate-200 hover:text-white flex items-center justify-center gap-2 hover:bg-white/[0.05] transition-all"
          >
            <span>Existing Member Login</span>
            <ChevronRight className="w-4 h-4 text-slate-400" />
          </Link>
        </motion.div>

        {/* Feature Highlights Pills */}
        <div className="mt-14 flex flex-wrap justify-center items-center gap-6 text-xs text-slate-400 font-medium">
          <div className="flex items-center gap-2 bg-slate-900/60 px-3.5 py-1.5 rounded-full border border-slate-800">
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            <span>FastAPI &amp; SQLAlchemy 2.0 Core</span>
          </div>
          <div className="flex items-center gap-2 bg-slate-900/60 px-3.5 py-1.5 rounded-full border border-slate-800">
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            <span>Redis OTP Pre-Verification Barrier</span>
          </div>
          <div className="flex items-center gap-2 bg-slate-900/60 px-3.5 py-1.5 rounded-full border border-slate-800">
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            <span>Hybrid EAV Reactive Board Engine</span>
          </div>
          <div className="flex items-center gap-2 bg-slate-900/60 px-3.5 py-1.5 rounded-full border border-slate-800">
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            <span>Zero Remote Telemetry Leaks</span>
          </div>
        </div>

        {/* Board Engine Hero Mockup */}
        <motion.div
          initial={{ opacity: 0, y: 40 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.4 }}
          className="mt-16 rounded-2xl p-1 bg-gradient-to-b from-indigo-500/30 via-slate-800/40 to-transparent shadow-2xl shadow-indigo-950/80"
        >
          <div className="rounded-xl bg-slate-900/90 border border-white/10 overflow-hidden shadow-2xl backdrop-blur-2xl">
            {/* Topbar of mockup */}
            <div className="px-5 py-3 border-b border-slate-800 flex items-center justify-between bg-slate-950/60 text-xs text-slate-400">
              <div className="flex items-center gap-2">
                <div className="w-3 h-3 rounded-full bg-red-500/80" />
                <div className="w-3 h-3 rounded-full bg-amber-500/80" />
                <div className="w-3 h-3 rounded-full bg-emerald-500/80" />
                <span className="ml-3 font-mono text-[11px] text-slate-400 font-semibold">QUADE CONNECT &bull; Sprint Q4 Executive Roadmap</span>
              </div>
              <div className="flex items-center gap-3">
                <span className="px-2.5 py-1 rounded bg-indigo-500/20 text-indigo-300 font-medium text-[11px]">ADMIN ROLE</span>
                <span className="text-slate-500 font-mono text-[11px]">Synced: 12ms</span>
              </div>
            </div>

            {/* Simulated Table */}
            <div className="p-6 text-left">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-3">
                  <div className="w-3 h-6 rounded bg-indigo-500" />
                  <h3 className="font-bold text-lg text-white">Engineering Deliverables</h3>
                  <span className="text-xs bg-slate-800 text-slate-300 px-2 py-0.5 rounded font-mono">3 Items</span>
                </div>
              </div>

              <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/50">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400 font-semibold bg-slate-900/70">
                      <th className="py-3 px-4 w-12">#</th>
                      <th className="py-3 px-4">ITEM NAME</th>
                      <th className="py-3 px-4 w-40 text-center">STATUS</th>
                      <th className="py-3 px-4 w-36">OWNER</th>
                      <th className="py-3 px-4 w-32">DUE DATE</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 font-medium">
                    <tr className="hover:bg-white/[0.02]">
                      <td className="py-3 px-4 text-slate-500">01</td>
                      <td className="py-3 px-4 text-white font-semibold">PostgreSQL &amp; Redis Cluster Initialization</td>
                      <td className="py-3 px-4 text-center">
                        <span className="inline-block px-3 py-1 rounded-md bg-emerald-500/20 text-emerald-400 font-bold text-[11px] border border-emerald-500/30">
                          DONE
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-300">Lead Architect</td>
                      <td className="py-3 px-4 text-slate-400">Nov 04, 2026</td>
                    </tr>
                    <tr className="hover:bg-white/[0.02]">
                      <td className="py-3 px-4 text-slate-500">02</td>
                      <td className="py-3 px-4 text-white font-semibold">Multi-Tenant OTP Auth &amp; Google SSO Gate</td>
                      <td className="py-3 px-4 text-center">
                        <span className="inline-block px-3 py-1 rounded-md bg-amber-500/20 text-amber-300 font-bold text-[11px] border border-amber-500/30">
                          WORKING ON IT
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-300">Security Eng</td>
                      <td className="py-3 px-4 text-slate-400">Nov 06, 2026</td>
                    </tr>
                    <tr className="hover:bg-white/[0.02]">
                      <td className="py-3 px-4 text-slate-500">03</td>
                      <td className="py-3 px-4 text-white font-semibold">Hybrid EAV Column Value Reactivity Engine</td>
                      <td className="py-3 px-4 text-center">
                        <span className="inline-block px-3 py-1 rounded-md bg-violet-500/20 text-violet-300 font-bold text-[11px] border border-violet-500/30">
                          IN REVIEW
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-300">Full-Stack Team</td>
                      <td className="py-3 px-4 text-slate-400">Nov 08, 2026</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </motion.div>
      </section>

      {/* Core Architectural Pillars */}
      <section id="features" className="py-24 px-6 max-w-7xl mx-auto relative">
        <div className="text-center max-w-3xl mx-auto mb-16">
          <h2 className="text-xs font-bold text-indigo-400 uppercase tracking-widest mb-3">Enterprise Grade</h2>
          <p className="text-3xl sm:text-4xl font-extrabold text-white tracking-tight">
            Engineered for mission-critical operations.
          </p>
          <p className="mt-3 text-slate-400 text-base">
            Every layer from the database schema to the client table renders with strict type safety, zero lock-in, and sub-second reactivity.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
          <div className="card border-slate-800 bg-slate-900/40 p-6 rounded-2xl relative overflow-hidden group hover:border-indigo-500/40 transition-all">
            <div className="w-12 h-12 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400 mb-5 group-hover:scale-110 transition-transform">
              <Workflow className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-white mb-2">Dynamic Board Engine</h3>
            <p className="text-sm text-slate-400 leading-relaxed">
              Hierarchical Workspaces &rarr; Boards &rarr; Groups &rarr; Items with real-time JSONB cell mutation and inline editing.
            </p>
          </div>

          <div className="card border-slate-800 bg-slate-900/40 p-6 rounded-2xl relative overflow-hidden group hover:border-violet-500/40 transition-all">
            <div className="w-12 h-12 rounded-xl bg-violet-500/10 border border-violet-500/20 flex items-center justify-center text-violet-400 mb-5 group-hover:scale-110 transition-transform">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-white mb-2">Zero-Leak Auth &amp; OTP</h3>
            <p className="text-sm text-slate-400 leading-relaxed">
              No phantom accounts. User records are staged exclusively in Redis TTL memory until verified by cryptographic 6-digit OTP.
            </p>
          </div>

          <div className="card border-slate-800 bg-slate-900/40 p-6 rounded-2xl relative overflow-hidden group hover:border-fuchsia-500/40 transition-all">
            <div className="w-12 h-12 rounded-xl bg-fuchsia-500/10 border border-fuchsia-500/20 flex items-center justify-center text-fuchsia-400 mb-5 group-hover:scale-110 transition-transform">
              <Users className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-white mb-2">Tri-Tier RBAC</h3>
            <p className="text-sm text-slate-400 leading-relaxed">
              Strict compartmentalization for <strong>Admin</strong> governance, <strong>User</strong> collaboration, and secure sandboxed <strong>Client</strong> portals.
            </p>
          </div>

          <div className="card border-slate-800 bg-slate-900/40 p-6 rounded-2xl relative overflow-hidden group hover:border-emerald-500/40 transition-all">
            <div className="w-12 h-12 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400 mb-5 group-hover:scale-110 transition-transform">
              <Server className="w-6 h-6" />
            </div>
            <h3 className="text-lg font-bold text-white mb-2">Self-Hosted Sovereignty</h3>
            <p className="text-sm text-slate-400 leading-relaxed">
              Run on your internal bare metal, private VPS, or on-prem Kubernetes cluster. Full control over all intellectual property.
            </p>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-12 px-6 max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-4">
        <div className="flex items-center gap-2">
          <div className="w-5 h-5 rounded bg-indigo-600 flex items-center justify-center">
            <Layers className="w-3 h-3 text-white" />
          </div>
          <span className="font-semibold text-slate-400">QUADE CONNECT</span>
          <span>&copy; 2026. Production Local-First Work Management.</span>
        </div>
        <div className="flex items-center gap-6">
          <Link to="/auth/login" className="hover:text-slate-300">Sign In</Link>
          <Link to="/auth/register" className="hover:text-slate-300">Register</Link>
          <span className="text-emerald-500 font-mono">&bull; System Online</span>
        </div>
      </footer>
    </div>
  );
}

