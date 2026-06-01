"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  Paperclip,
  Upload,
  Download,
  Trash2,
  FileText,
  Image,
  File,
  Loader2,
  AlertCircle,
  ExternalLink,
  X,
  Check,
} from "lucide-react";
import type { AttachmentResponse } from "@/types";
import {
  getAttachments,
  uploadAttachment,
  deleteAttachment,
  getAttachmentDownloadUrl,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface AttachmentsPanelProps {
  incidentId: string;
  refreshKey?: number;
  onRefresh?: () => void;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatTimeAgo(dateStr: string): string {
  const now = Date.now();
  const date = new Date(dateStr).getTime();
  const diffMs = now - date;
  const diffSec = Math.floor(diffMs / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDays = Math.floor(diffHr / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return new Date(dateStr).toLocaleDateString();
}

function getFileIcon(contentType: string) {
  if (contentType.startsWith("image/")) return Image;
  if (contentType.includes("pdf")) return FileText;
  return File;
}

export default function AttachmentsPanel({ incidentId, refreshKey = 0, onRefresh }: AttachmentsPanelProps) {
  const { user } = useAuth();
  const [attachments, setAttachments] = useState<AttachmentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchAttachments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await getAttachments(incidentId, 100, 0);
      setAttachments(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load attachments");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchAttachments();
  }, [fetchAttachments, refreshKey]);

  // ── Upload ──────────────────────────────────────────────────────
  const handleUpload = useCallback(async (file: File) => {
    setUploading(true);
    setUploadError(null);
    try {
      await uploadAttachment(incidentId, file);
      await fetchAttachments();
      onRefresh?.();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }, [incidentId, fetchAttachments, onRefresh]);

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) handleUpload(file);
    e.target.value = "";
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleUpload(file);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(true);
  };

  const handleDragLeave = () => setDragOver(false);

  // ── Delete ──────────────────────────────────────────────────────
  const handleDelete = useCallback(async (attachmentId: string) => {
    setDeleting(attachmentId);
    try {
      await deleteAttachment(attachmentId);
      await fetchAttachments();
    } catch {
      // silently fail
    } finally {
      setDeleting(null);
    }
  }, [fetchAttachments]);

  // ── Render ──────────────────────────────────────────────────────
  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-4 py-3">
        <div className="flex items-center gap-2">
          <Paperclip className="h-4 w-4 text-orange-400" />
          <h3 className="text-xs font-semibold text-soc-100">Evidence</h3>
          <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
            {total}
          </span>
        </div>
      </div>

      {/* Upload area */}
      <div
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        className={`mx-4 mt-3 rounded-xl border-2 border-dashed p-4 text-center transition-colors ${
          dragOver
            ? "border-blue-500/50 bg-blue-500/5"
            : "border-soc-700/40 hover:border-soc-600/60"
        }`}
      >
        <input
          ref={fileInputRef}
          type="file"
          onChange={handleFileSelect}
          className="hidden"
          accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.txt,.csv,.json"
        />
        
        {uploading ? (
          <div className="flex flex-col items-center gap-2">
            <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
            <p className="text-xs text-soc-400">Uploading...</p>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-1.5">
            <Upload className="h-5 w-5 text-soc-500" />
            <p className="text-xs text-soc-400">
              Drop a file or{" "}
              <button
                onClick={() => fileInputRef.current?.click()}
                className="text-blue-400 hover:text-blue-300 font-medium"
              >
                browse
              </button>
            </p>
            <p className="text-[10px] text-soc-600">
              PNG, JPG, PDF, TXT, CSV, JSON — max 10 MB
            </p>
          </div>
        )}

        {uploadError && (
          <div className="mt-2 flex items-center gap-1.5 rounded-lg bg-red-500/10 px-3 py-1.5">
            <AlertCircle className="h-3 w-3 flex-shrink-0 text-red-400" />
            <p className="text-[10px] text-red-300">{uploadError}</p>
          </div>
        )}
      </div>

      {/* Attachment list */}
      <div className="flex-1 overflow-y-auto mt-2">
        {loading ? (
          <div className="flex items-center justify-center py-8">
            <Loader2 className="h-5 w-5 animate-spin text-soc-500" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center py-8 text-center px-4">
            <AlertCircle className="mb-2 h-6 w-6 text-red-500/60" />
            <p className="text-xs text-red-400/70">{error}</p>
          </div>
        ) : attachments.length === 0 ? (
          <div className="flex flex-col items-center py-8 text-center px-4">
            <Paperclip className="mb-2 h-6 w-6 text-soc-600" />
            <p className="text-xs text-soc-500">No evidence uploaded yet</p>
            <p className="mt-1 text-[10px] text-soc-600">
              Upload files to attach evidence to this case
            </p>
          </div>
        ) : (
          <div className="divide-y divide-soc-700/20 px-4">
            {attachments.map((att) => {
              const FileIcon = getFileIcon(att.content_type);
              const canDelete = user?.id === att.uploaded_by || user?.role === "admin";
              const downloadUrl = getAttachmentDownloadUrl(att.id);

              return (
                <div
                  key={att.id}
                  className="group flex items-center gap-3 py-2.5"
                >
                  {/* Icon */}
                  <div className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg bg-soc-700/30">
                    <FileIcon className="h-4 w-4 text-soc-400" />
                  </div>

                  {/* Info */}
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-medium text-soc-200 truncate">
                      {att.filename}
                    </p>
                    <div className="flex items-center gap-2 mt-0.5">
                      <span className="text-[10px] text-soc-500">
                        {formatFileSize(att.file_size)}
                      </span>
                      <span className="text-[10px] text-soc-500">·</span>
                      <span className="text-[10px] text-soc-500">
                        {formatTimeAgo(att.created_at.toString())}
                      </span>
                      {att.uploader_display_name && (
                        <>
                          <span className="text-[10px] text-soc-500">·</span>
                          <span className="text-[10px] text-soc-500">
                            by {att.uploader_display_name}
                          </span>
                        </>
                      )}
                    </div>
                    <p className="text-[9px] text-soc-600 font-mono mt-0.5">
                      SHA-256: {att.sha256_hash.slice(0, 16)}...
                    </p>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                    <a
                      href={downloadUrl}
                      download={att.filename}
                      className="rounded-lg p-1.5 text-soc-500 hover:text-blue-400 hover:bg-soc-700/30 transition-colors"
                      title="Download"
                    >
                      <Download className="h-3.5 w-3.5" />
                    </a>
                    <a
                      href={downloadUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rounded-lg p-1.5 text-soc-500 hover:text-soc-300 hover:bg-soc-700/30 transition-colors"
                      title="Open in new tab"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                    {canDelete && (
                      <button
                        onClick={() => handleDelete(att.id)}
                        disabled={deleting === att.id}
                        className="rounded-lg p-1.5 text-soc-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                        title="Delete"
                      >
                        {deleting === att.id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Trash2 className="h-3.5 w-3.5" />
                        )}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
