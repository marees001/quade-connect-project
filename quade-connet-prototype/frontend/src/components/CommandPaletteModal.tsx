import React, { useEffect } from 'react';
import { Command } from 'cmdk';
import { useNavigate } from 'react-router-dom';
import {
  Award,
  BarChart3,
  BookOpen,
  Calendar,
  ClipboardCheck,
  Cpu,
  FolderKanban,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Plus,
  Search,
  Sparkles,
  Users,
  X,
} from 'lucide-react';

interface CommandPaletteModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  role: string;
  onOpenCheckOut?: () => void;
}

export default function CommandPaletteModal({
  open,
  onOpenChange,
  role,
  onOpenCheckOut,
}: CommandPaletteModalProps) {
  const navigate = useNavigate();

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if ((e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(!open);
      } else if (e.key === 'Escape' && open) {
        onOpenChange(false);
      }
    };
    window.addEventListener('keydown', down);
    return () => window.removeEventListener('keydown', down);
  }, [open, onOpenChange]);

  if (!open) return null;

  const go = (path: string) => {
    onOpenChange(false);
    navigate(path);
  };

  const r = (role || '').toLowerCase();
  const isManager = r === 'admin' || r === 'product_engineer';

  return (
    <div
      className="fixed inset-0 z-[70] bg-black/70 backdrop-blur-sm flex items-start justify-center pt-[14vh] px-4"
      onClick={() => onOpenChange(false)}
    >
      <div
        className="w-full max-w-xl bg-[#141520] border border-[#25273a] rounded-xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <Command className="w-full text-slate-200">
          <div className="flex items-center gap-2.5 px-4 py-3 border-b border-[#25273a] bg-[#1a1b26]">
            <Search className="w-4 h-4 text-[#a98ae8] shrink-0" />
            <Command.Input
              autoFocus
              placeholder="Type a command, jump to a workspace, or ask QUADE AI..."
              className="w-full bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => onOpenChange(false)}
              className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
              aria-label="Close command palette"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <Command.List className="max-h-80 overflow-y-auto p-2 space-y-2">
            <Command.Empty className="py-8 text-center text-xs text-slate-500">
              No matching commands found.
            </Command.Empty>

            <Command.Group
              heading="Navigation"
              className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-slate-500"
            >
              <Command.Item
                onSelect={() => go('/dashboard')}
                className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
              >
                <LayoutDashboard className="w-3.5 h-3.5 text-[#a98ae8]" />
                <span>Workspace Overview</span>
              </Command.Item>

              {isManager && (
                <>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin?view=projects')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <FolderKanban className="w-3.5 h-3.5 text-[#36c9c0]" />
                    <span>Projects Portfolio</span>
                  </Command.Item>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin?view=work-orders')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <ListChecks className="w-3.5 h-3.5 text-[#a98ae8]" />
                    <span>Work Orders &amp; WBS</span>
                  </Command.Item>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin?view=review-queue')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <ClipboardCheck className="w-3.5 h-3.5 text-amber-400" />
                    <span>Approvals &amp; Review Queue</span>
                  </Command.Item>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin/analytics')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <BarChart3 className="w-3.5 h-3.5 text-[#36c9c0]" />
                    <span>Executive Analytics &amp; Profitability</span>
                  </Command.Item>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin?view=kpi')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <Award className="w-3.5 h-3.5 text-amber-400" />
                    <span>Employee KPI &amp; Performance Leaderboard</span>
                  </Command.Item>
                  <Command.Item
                    onSelect={() => go('/dashboard/admin?view=team')}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                  >
                    <Users className="w-3.5 h-3.5 text-slate-300" />
                    <span>People &amp; Team Management</span>
                  </Command.Item>
                </>
              )}

              <Command.Item
                onSelect={() => go('/dashboard/qc?tab=automation')}
                className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
              >
                <Cpu className="w-3.5 h-3.5 text-[#36c9c0]" />
                <span>QC Automation Engine (R1–R6, B1)</span>
              </Command.Item>

              <Command.Item
                onSelect={() => go('/dashboard/employee?tab=learning')}
                className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
              >
                <BookOpen className="w-3.5 h-3.5 text-[#a98ae8]" />
                <span>Learning Center &amp; SOP Study Materials</span>
              </Command.Item>
            </Command.Group>

            <Command.Group
              heading="Quick Actions"
              className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-slate-500"
            >
              {isManager && (
                <Command.Item
                  onSelect={() => go('/dashboard/admin?view=projects&action=new')}
                  className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                >
                  <Plus className="w-3.5 h-3.5 text-[#a98ae8]" />
                  <span>Create New Project / Work Order</span>
                </Command.Item>
              )}
              {onOpenCheckOut && (
                <Command.Item
                  onSelect={() => {
                    onOpenChange(false);
                    onOpenCheckOut();
                  }}
                  className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
                >
                  <LogOut className="w-3.5 h-3.5 text-[#36c9c0]" />
                  <span>End Day &amp; Submit EOD Check-Out Summary</span>
                </Command.Item>
              )}
              <Command.Item
                onSelect={() => {
                  onOpenChange(false);
                  window.dispatchEvent(new CustomEvent('quade:open-ai-chat'));
                }}
                className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
              >
                <Sparkles className="w-3.5 h-3.5 text-[#a98ae8]" />
                <span>Ask QUADE AI Assistant</span>
              </Command.Item>
              <Command.Item
                onSelect={() => {
                  onOpenChange(false);
                  window.open('https://calendar.google.com/calendar/u/0/r', '_blank', 'noopener,noreferrer');
                }}
                className="flex items-center gap-2.5 px-3 py-2 rounded-md text-xs text-slate-200 cursor-pointer aria-selected:bg-[#a98ae8]/15 aria-selected:text-[#a98ae8]"
              >
                <Calendar className="w-3.5 h-3.5 text-[#36c9c0]" />
                <span>Connect / Open Google Calendar</span>
              </Command.Item>
            </Command.Group>
          </Command.List>

          <div className="px-4 py-2 border-t border-[#25273a] bg-[#101116] flex items-center justify-between text-[11px] text-slate-500">
            <span>Autocat Command Palette</span>
            <span>ESC to close · Enter to run</span>
          </div>
        </Command>
      </div>
    </div>
  );
}
