import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  CheckCircle2,
  Clock,
  GraduationCap,
  PlayCircle,
  Sparkles,
  X,
} from 'lucide-react';
import { employeeAPI, type LearningCourseRecord } from '../lib/api';

interface LearningCenterProps {
  highlightCourseId?: string | null;
  onNotify?: (msg: string) => void;
}

export default function LearningCenter({
  highlightCourseId,
  onNotify,
}: LearningCenterProps) {
  const [courses, setCourses] = useState<LearningCourseRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeCourse, setActiveCourse] = useState<LearningCourseRecord | null>(null);
  const [updatingProgress, setUpdatingProgress] = useState(false);
  const [filterCat, setFilterCat] = useState<string>('ALL');

  const loadCourses = useCallback(async () => {
    setLoading(true);
    try {
      const list = await employeeAPI.listCourses();
      setCourses(list);
      if (highlightCourseId) {
        const match = list.find((c) => c.id === highlightCourseId);
        if (match) setActiveCourse(match);
      }
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not load Learning Center courses.');
    } finally {
      setLoading(false);
    }
  }, [highlightCourseId, onNotify]);

  useEffect(() => {
    void loadCourses();
  }, [loadCourses]);

  const handleSetProgress = async (course: LearningCourseRecord, pct: number) => {
    setUpdatingProgress(true);
    try {
      const updated = await employeeAPI.updateCourseProgress(course.id, pct);
      setCourses((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setActiveCourse(updated);
      onNotify?.(
        pct >= 100
          ? `Completed "${course.title}" (100%) — Achievement Badge Awarded!`
          : `Saved progress on "${course.title}": Watched ${pct}%`
      );
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not update course progress.');
    } finally {
      setUpdatingProgress(false);
    }
  };

  const categories = ['ALL', ...Array.from(new Set(courses.map((c) => c.category)))];
  const filteredCourses =
    filterCat === 'ALL' ? courses : courses.filter((c) => c.category === filterCat);

  const completedCount = courses.filter((c) => c.progress >= 100).length;
  const assignedCount = courses.filter((c) => c.assigned_work_order_code).length;

  return (
    <div className="space-y-5">
      {/* Header Banner */}
      <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 flex flex-col md:flex-row md:items-center justify-between gap-4 shadow-lg">
        <div>
          <h2 className="text-base font-extrabold text-white flex items-center gap-2">
            <GraduationCap className="w-5 h-5 text-[#a98ae8]" />
            <span>QUADE Millwork Learning Center &amp; SOP Academy</span>
          </h2>
          <p className="text-xs text-[#8c8d9e] mt-1">
            Watch AWI Premium Grade drafting tutorials, 101 QC Checklist walkthroughs, and complete
            any training modules assigned during QC reviews.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <div className="px-3.5 py-2 rounded-lg bg-[#102926] border border-[#36c9c0]/30 text-[#36c9c0] font-bold">
            Completed: {completedCount} / {courses.length}
          </div>
          {assignedCount > 0 && (
            <div className="px-3.5 py-2 rounded-lg bg-[#2d2212] border border-[#f0b45a]/40 text-[#f0b45a] font-bold">
              QC Assigned: {assignedCount}
            </div>
          )}
        </div>
      </div>

      {/* Category Filter Pills */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1 text-xs">
        {categories.map((cat) => (
          <button
            key={cat}
            type="button"
            onClick={() => setFilterCat(cat)}
            className={`px-3.5 py-1.5 rounded-lg font-bold whitespace-nowrap transition ${
              filterCat === cat
                ? 'bg-[#a98ae8] text-[#101116]'
                : 'bg-[#141520] text-[#8c8d9e] border border-[#25273a] hover:text-white'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Course Cards Grid */}
      {loading ? (
        <div className="p-10 text-center text-xs text-[#8c8d9e]">
          Loading training modules...
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {filteredCourses.map((course) => {
            const isDone = course.progress >= 100;
            const isAssigned = Boolean(course.assigned_work_order_code);

            return (
              <div
                key={course.id}
                onClick={() => setActiveCourse(course)}
                className={`bg-[#141520] border rounded-xl overflow-hidden flex flex-col justify-between cursor-pointer transition group shadow-lg ${
                  isAssigned && !isDone
                    ? 'border-[#f0b45a]/70 hover:border-[#f0b45a]'
                    : 'border-[#25273a] hover:border-[#a98ae8]'
                }`}
              >
                <div>
                  {/* Architectural Blueprint Thumbnail */}
                  <div className="h-36 bg-gradient-to-br from-[#1c162b] via-[#131b2e] to-[#0f262a] border-b border-[#25273a] p-4 flex flex-col justify-between relative overflow-hidden">
                    <div className="flex items-center justify-between z-10">
                      <span className="px-2.5 py-0.5 rounded bg-[#101116]/80 border border-[#a98ae8]/40 text-[#a98ae8] font-mono text-[10px] font-bold">
                        {course.thumbnail_label || course.category}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-[#101116]/80 text-[#a5a3b2] text-[10px] font-mono inline-flex items-center gap-1">
                        <Clock className="w-3 h-3 text-[#36c9c0]" />
                        <span>{course.duration_minutes}m</span>
                      </span>
                    </div>

                    <div className="my-auto flex items-center justify-center z-10">
                      <div className="w-11 h-11 rounded-full bg-[#a98ae8]/20 group-hover:bg-[#a98ae8] border border-[#a98ae8]/50 flex items-center justify-center transition">
                        <PlayCircle className="w-6 h-6 text-[#a98ae8] group-hover:text-[#101116] transition" />
                      </div>
                    </div>

                    <div className="flex items-center justify-between z-10 text-[10px]">
                      <span className="text-[#36c9c0] font-semibold">{course.category}</span>
                      {isAssigned && (
                        <span className="px-2 py-0.5 rounded bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 font-extrabold">
                          Assigned for {course.assigned_work_order_code}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Card Body */}
                  <div className="p-4 space-y-2">
                    <h3 className="text-sm font-bold text-white group-hover:text-[#a98ae8] transition leading-snug">
                      {course.title}
                    </h3>
                    <p className="text-xs text-[#8c8d9e] line-clamp-2 leading-relaxed">
                      {course.description}
                    </p>
                  </div>
                </div>

                {/* Progress Bar Footer */}
                <div className="px-4 pb-4 pt-2 space-y-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-[#a5a3b2] font-semibold">
                      {isDone
                        ? 'Completed (100%)'
                        : course.progress > 0
                        ? `Watched ${course.progress}%`
                        : 'Not Started (0%)'}
                    </span>
                    <span
                      className={`font-mono font-bold ${
                        isDone ? 'text-[#36c9c0]' : 'text-[#a98ae8]'
                      }`}
                    >
                      {course.progress}%
                    </span>
                  </div>
                  <div className="h-2 w-full bg-[#10111a] rounded-full overflow-hidden border border-[#25273a]">
                    <div
                      style={{ width: `${course.progress}%` }}
                      className={`h-full rounded-full transition-all duration-300 ${
                        isDone
                          ? 'bg-[#36c9c0]'
                          : 'bg-gradient-to-r from-[#a98ae8] to-[#36c9c0]'
                      }`}
                    />
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Video Player & SOP Modal */}
      {activeCourse && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-2xl w-full shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-[#221938] text-[#a98ae8] font-mono text-[10px] font-bold">
                    {activeCourse.category}
                  </span>
                  {activeCourse.assigned_work_order_code && (
                    <span className="px-2 py-0.5 rounded bg-[#2d2212] text-[#f0b45a] text-[10px] font-bold">
                      Linked to {activeCourse.assigned_work_order_code}
                    </span>
                  )}
                </div>
                <h3 className="text-sm font-bold text-white mt-1">{activeCourse.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setActiveCourse(null)}
                className="p-1.5 rounded-lg text-[#8c8d9e] hover:text-white hover:bg-[#1e1f30]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-4 text-xs">
              {/* Embedded HTML5 Video Player */}
              <div className="rounded-xl overflow-hidden bg-black border border-[#25273a] aspect-video">
                <video
                  key={activeCourse.video_url}
                  src={activeCourse.video_url}
                  controls
                  onTimeUpdate={(e) => {
                    const vid = e.currentTarget;
                    if (vid.duration > 0) {
                      const ratio = Math.round((vid.currentTime / vid.duration) * 100);
                      if (ratio >= 95 && activeCourse.progress < 100 && !updatingProgress) {
                        void handleSetProgress(activeCourse, 100);
                      } else if (
                        ratio >= 50 &&
                        activeCourse.progress < 50 &&
                        !updatingProgress
                      ) {
                        void handleSetProgress(activeCourse, 50);
                      }
                    }
                  }}
                  className="w-full h-full object-cover"
                />
              </div>

              <div className="p-4 rounded-xl bg-[#10111a] border border-[#25273a] space-y-1.5">
                <div className="font-bold text-white flex items-center gap-1.5">
                  <BookOpen className="w-3.5 h-3.5 text-[#36c9c0]" />
                  <span>SOP Summary &amp; Key Inspection Takeaways</span>
                </div>
                <p className="text-[#a5a3b2] leading-relaxed">{activeCourse.description}</p>
              </div>

              {/* Progress Controls */}
              <div className="p-4 rounded-xl bg-[#10111a] border border-[#25273a] space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-white">
                    Course Progress: Watched {activeCourse.progress}%
                  </span>
                  {activeCourse.progress >= 100 && (
                    <span className="inline-flex items-center gap-1 text-[#36c9c0] font-bold">
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>Completed</span>
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {[25, 50, 75, 100].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      disabled={updatingProgress}
                      onClick={() => void handleSetProgress(activeCourse, pct)}
                      className={`px-3.5 py-1.5 rounded-lg font-bold transition ${
                        activeCourse.progress === pct
                          ? 'bg-[#36c9c0] text-[#0c1618]'
                          : 'bg-[#1b1c2b] hover:bg-[#25273a] text-white border border-[#2a2c40]'
                      }`}
                    >
                      {pct === 100 ? (
                        <span className="inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>Mark 100% Complete</span>
                        </span>
                      ) : (
                        `Watched ${pct}%`
                      )}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
