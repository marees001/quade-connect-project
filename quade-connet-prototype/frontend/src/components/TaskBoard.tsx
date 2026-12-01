import React, { useState } from 'react';
import { Clock, Calendar, User as UserIcon, GripVertical, CheckCircle2 } from 'lucide-react';
import { taskAPI, type TaskRecord } from '../lib/api';

const COLUMNS: Array<{
  key: 'Todo' | 'In Progress' | 'Done';
  label: string;
  accent: string;
  badgeBg: string;
}> = [
  {
    key: 'Todo',
    label: 'Todo',
    accent: 'border-[#8c8d9e]/40',
    badgeBg: 'bg-[#202130] text-[#a5a3b2]',
  },
  {
    key: 'In Progress',
    label: 'In Progress',
    accent: 'border-[#f0b45a]/40',
    badgeBg: 'bg-[#2d2212] text-[#f0b45a]',
  },
  {
    key: 'Done',
    label: 'Done',
    accent: 'border-[#36c9c0]/40',
    badgeBg: 'bg-[#102926] text-[#36c9c0]',
  },
];

interface TaskBoardProps {
  tasks: TaskRecord[];
  onTasksChange: (updated: TaskRecord[]) => void;
  onNotify?: (msg: string) => void;
}

export default function TaskBoard({ tasks, onTasksChange, onNotify }: TaskBoardProps) {
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [dragOverCol, setDragOverCol] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const normalizeStatus = (raw?: string): 'Todo' | 'In Progress' | 'Done' => {
    const val = (raw || 'Todo').trim();
    if (val === 'In Progress' || val.toLowerCase() === 'in_progress') return 'In Progress';
    if (val === 'Done' || val.toLowerCase() === 'completed') return 'Done';
    return 'Todo';
  };

  const handleStatusUpdate = async (task: TaskRecord, newStatus: 'Todo' | 'In Progress' | 'Done') => {
    if (normalizeStatus(task.status) === newStatus) return;
    setUpdatingId(task.id);
    try {
      const updated = await taskAPI.update(task.id, { status: newStatus });
      const next = tasks.map((t) => (t.id === task.id ? updated : t));
      onTasksChange(next);
      onNotify?.(`Task "${task.title}" moved to ${newStatus}.`);
    } catch (err: any) {
      onNotify?.(err?.message || 'Failed to update task status.');
    } finally {
      setUpdatingId(null);
    }
  };

  const handleDragStart = (e: React.DragEvent, taskId: string) => {
    e.dataTransfer.setData('text/plain', taskId);
    setDraggingId(taskId);
  };

  const handleDrop = async (e: React.DragEvent, targetCol: 'Todo' | 'In Progress' | 'Done') => {
    e.preventDefault();
    const taskId = e.dataTransfer.getData('text/plain') || draggingId;
    setDraggingId(null);
    setDragOverCol(null);
    if (!taskId) return;
    const task = tasks.find((t) => t.id === taskId);
    if (task) {
      await handleStatusUpdate(task, targetCol);
    }
  };

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
      {COLUMNS.map((col) => {
        const colTasks = tasks.filter((t) => normalizeStatus(t.status) === col.key);
        const isOver = dragOverCol === col.key;

        return (
          <div
            key={col.key}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOverCol(col.key);
            }}
            onDragLeave={() => setDragOverCol(null)}
            onDrop={(e) => void handleDrop(e, col.key)}
            className={`rounded-[10px] bg-[#0f1018] border p-3 flex flex-col min-h-[200px] transition ${
              isOver ? 'border-[#a98ae8] bg-[#181424]' : 'border-[#25273a]'
            }`}
          >
            <div className="flex items-center justify-between pb-2.5 mb-2.5 border-b border-[#202130]">
              <span className="text-xs font-bold text-white flex items-center gap-1.5">
                <span>{col.label}</span>
              </span>
              <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${col.badgeBg}`}>
                {colTasks.length}
              </span>
            </div>

            <div className="space-y-2.5 flex-1">
              {colTasks.length === 0 ? (
                <div className="h-28 rounded-[8px] border border-dashed border-[#25273a] flex items-center justify-center text-[11px] text-[#6e7085]">
                  Drop tasks here
                </div>
              ) : (
                colTasks.map((task) => (
                  <div
                    key={task.id}
                    draggable
                    onDragStart={(e) => handleDragStart(e, task.id)}
                    onDragEnd={() => {
                      setDraggingId(null);
                      setDragOverCol(null);
                    }}
                    className={`p-3 rounded-[8px] bg-[#161724] border ${col.accent} hover:border-[#a98ae8] transition cursor-grab active:cursor-grabbing space-y-2 ${
                      updatingId === task.id ? 'opacity-60 pointer-events-none' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="text-xs font-bold text-white leading-snug">{task.title}</div>
                      <GripVertical className="w-3.5 h-3.5 text-[#6e7085] shrink-0" />
                    </div>

                    {task.description && (
                      <p className="text-[11px] text-[#8c8d9e] line-clamp-2">{task.description}</p>
                    )}

                    <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#a5a3b2] pt-1">
                      <span className="px-2 py-0.5 rounded bg-[#202130] flex items-center gap-1">
                        <UserIcon className="w-3 h-3 text-[#a98ae8]" />
                        <span>{task.assigned_user_name || 'Unassigned'}</span>
                      </span>

                      {task.due_date && (
                        <span className="px-2 py-0.5 rounded bg-[#202130] flex items-center gap-1">
                          <Calendar className="w-3 h-3 text-[#36c9c0]" />
                          <span>{task.due_date}</span>
                        </span>
                      )}

                      {task.estimated_hours > 0 && (
                        <span className="px-2 py-0.5 rounded bg-[#202130] flex items-center gap-1 font-mono">
                          <Clock className="w-3 h-3 text-[#f0b45a]" />
                          <span>{task.estimated_hours}h</span>
                        </span>
                      )}
                    </div>

                    {task.notes && (
                      <div className="text-[10.5px] text-[#c0bed0] bg-[#10111a] border border-[#25273a] rounded px-2 py-1">
                        <span className="text-[#8c8d9e] font-semibold">Note: </span>
                        {task.notes}
                      </div>
                    )}

                    <div className="flex items-center justify-between pt-1.5 border-t border-[#202130]">
                      <span className="text-[10px] text-[#6e7085]">Quick status:</span>
                      <div className="flex items-center gap-1">
                        {COLUMNS.map((target) => {
                          const active = normalizeStatus(task.status) === target.key;
                          return (
                            <button
                              key={target.key}
                              type="button"
                              disabled={active || updatingId === task.id}
                              onClick={() => void handleStatusUpdate(task, target.key)}
                              className={`px-1.5 py-0.5 rounded text-[9.5px] font-semibold transition ${
                                active
                                  ? 'bg-[#302044] text-[#a98ae8] cursor-default'
                                  : 'bg-[#1e1f2e] text-[#8c8d9e] hover:text-white'
                              }`}
                            >
                              {target.key === 'Done' && active && (
                                <CheckCircle2 className="w-2.5 h-2.5 inline mr-0.5" />
                              )}
                              {target.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
