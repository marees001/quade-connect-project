import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Folder, FolderPlus, Trash2, Upload, Cloud } from 'lucide-react';
import { projectFolderAPI, type ProjectFolderRecord } from '../lib/api';

interface ProjectFoldersPanelProps {
  projectId: string;
  onNotify: (msg: string) => void;
}

export default function ProjectFoldersPanel({ projectId, onNotify }: ProjectFoldersPanelProps) {
  const [folders, setFolders] = useState<ProjectFolderRecord[]>([]);
  const [newFolderName, setNewFolderName] = useState('');
  const [selectedFolder, setSelectedFolder] = useState<ProjectFolderRecord | null>(null);
  const [creating, setCreating] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const loadFolders = useCallback(async () => {
    if (!projectId) return;
    try {
      const list = await projectFolderAPI.list(projectId);
      setFolders(list);
      setSelectedFolder((prev) => {
        if (prev && list.some((f) => f.id === prev.id)) return prev;
        return list[0] || null;
      });
    } catch {
      // ignore initial load error
    }
  }, [projectId]);

  useEffect(() => {
    void loadFolders();
  }, [loadFolders]);

  const handleCreateFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newFolderName.trim();
    if (!trimmed) return;
    setCreating(true);
    try {
      const created = await projectFolderAPI.create(projectId, { name: trimmed });
      setNewFolderName('');
      setSelectedFolder(created);
      onNotify(`Created S3 folder "${created.name}" (${created.s3_prefix})`);
      await loadFolders();
    } catch (err: any) {
      onNotify(err?.message || 'Could not create folder.');
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteFolder = async (folder: ProjectFolderRecord) => {
    try {
      await projectFolderAPI.remove(projectId, folder.id);
      onNotify(`Removed folder "${folder.name}".`);
      await loadFolders();
    } catch (err: any) {
      onNotify(err?.message || 'Could not delete folder.');
    }
  };

  const handleUploadToFolder = async (file: File | null) => {
    if (!file || !selectedFolder) return;
    setUploading(true);
    try {
      const presigned = await projectFolderAPI.getUploadUrl(
        projectId,
        selectedFolder.id,
        file.name,
        file.type || 'application/octet-stream'
      );
      if (presigned.upload_url && presigned.upload_url.startsWith('http')) {
        await fetch(presigned.upload_url, {
          method: 'PUT',
          headers: { 'Content-Type': file.type || 'application/octet-stream' },
          body: file,
        });
      }
      onNotify(`Prepared S3 upload under ${presigned.s3_key}.`);
    } catch (err: any) {
      onNotify(err?.message || 'Folder upload failed.');
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className="bg-[#141520] border border-[#25273a] rounded-[10px] overflow-hidden text-xs">
      <div className="p-4 bg-[#181825] border-b border-[#25273a] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Cloud className="w-4 h-4 text-[#36c9c0]" />
          <div>
            <div className="font-bold text-white">S3 Project Folders ({folders.length})</div>
            <div className="text-[11px] text-[#8c8d9e]">
              Persistent database folders mapped to <span className="font-mono">{'{client}-{project}/{folder_name}/'}</span>
            </div>
          </div>
        </div>

        <form onSubmit={(e) => void handleCreateFolder(e)} className="flex items-center gap-2">
          <input
            type="text"
            value={newFolderName}
            onChange={(e) => setNewFolderName(e.target.value)}
            placeholder="New folder (e.g. Shop Drawings)"
            className="bg-[#10111a] border border-[#2a2c40] rounded-lg px-3 py-1.5 text-xs text-white focus:border-[#a98ae8] focus:outline-none w-52"
          />
          <button
            type="submit"
            disabled={creating || !newFolderName.trim()}
            className="px-3 py-1.5 rounded-lg bg-[#302044] hover:bg-[#3d2857] text-[#f3f2f7] font-bold inline-flex items-center gap-1.5 border border-[#a98ae8]/40 disabled:opacity-40"
          >
            <FolderPlus className="w-3.5 h-3.5 text-[#a98ae8]" />
            <span>{creating ? 'Creating...' : 'Create Folder'}</span>
          </button>
        </form>
      </div>

      <div className="p-4 space-y-3">
        {folders.length === 0 ? (
          <div className="text-center py-6 text-[#8c8d9e]">
            No custom S3 folders created yet. Create a folder above to generate its S3 prefix.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {folders.map((folder) => {
              const active = selectedFolder?.id === folder.id;
              return (
                <div
                  key={folder.id}
                  onClick={() => setSelectedFolder(folder)}
                  className={`p-3 rounded-lg border cursor-pointer transition flex items-start justify-between gap-2 ${
                    active
                      ? 'bg-[#302044]/60 border-[#a98ae8]'
                      : 'bg-[#10111a] border-[#25273a] hover:border-[#3d3f5c]'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="font-bold text-white flex items-center gap-1.5">
                      <Folder className="w-3.5 h-3.5 text-[#a98ae8] shrink-0" />
                      <span className="truncate">{folder.name}</span>
                    </div>
                    <div className="font-mono text-[10px] text-[#36c9c0] mt-1 truncate">
                      {folder.s3_prefix}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleDeleteFolder(folder);
                    }}
                    title="Delete folder"
                    className="p-1 rounded text-[#8c8d9e] hover:text-[#f87171] hover:bg-[#2b1419]"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {selectedFolder && (
          <div className="pt-3 border-t border-[#25273a] flex flex-wrap items-center justify-between gap-3">
            <div className="text-[11px] text-[#a5a3b2]">
              Active Upload Target:{' '}
              <span className="font-mono font-bold text-[#36c9c0]">{selectedFolder.s3_prefix}</span>
            </div>
            <div>
              <input
                ref={fileRef}
                type="file"
                className="hidden"
                onChange={(e) => void handleUploadToFolder(e.target.files?.[0] || null)}
              />
              <button
                type="button"
                disabled={uploading}
                onClick={() => fileRef.current?.click()}
                className="px-3 py-1.5 rounded-lg bg-[#10b981] hover:bg-[#34d399] text-[#081510] font-extrabold inline-flex items-center gap-1.5 disabled:opacity-50"
              >
                <Upload className="w-3.5 h-3.5" />
                <span>{uploading ? 'Uploading...' : `Upload to "${selectedFolder.name}"`}</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
