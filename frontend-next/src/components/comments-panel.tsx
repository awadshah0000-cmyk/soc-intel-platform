"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  MessageSquare,
  Send,
  Trash2,
  User,
  Loader2,
  AlertCircle,
  AtSign,
  ChevronDown,
  ChevronRight,
} from "lucide-react";
import type { CommentResponse, UserListItem } from "@/types";
import { getComments, createComment, deleteComment, listUsers } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface CommentsPanelProps {
  incidentId: string;
  refreshKey?: number;
  onRefresh?: () => void;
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

function getInitials(name: string | null | undefined): string {
  if (!name) return "??";
  return name
    .split(" ")
    .map((n) => n[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}

export default function CommentsPanel({ incidentId, refreshKey = 0, onRefresh }: CommentsPanelProps) {
  const { user } = useAuth();
  const [comments, setComments] = useState<CommentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [newComment, setNewComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [users, setUsers] = useState<UserListItem[]>([]);
  const [showMentionSuggestions, setShowMentionSuggestions] = useState(false);
  const [mentionSearch, setMentionSearch] = useState("");
  const [mentionCursorPos, setMentionCursorPos] = useState(0);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [expandedReplies, setExpandedReplies] = useState<Set<string>>(new Set());

  const fetchComments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await getComments(incidentId, 100, 0);
      setComments(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load comments");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    fetchComments();
  }, [fetchComments, refreshKey]);

  // Load users for mention suggestions
  useEffect(() => {
    listUsers().then(setUsers).catch(() => {});
  }, []);

  // ── @mention detection ──────────────────────────────────────────
  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const value = e.target.value;
    const pos = e.target.selectionStart || 0;
    setNewComment(value);
    setMentionCursorPos(pos);

    // Detect @ pattern
    const textBefore = value.slice(0, pos);
    const atMatch = textBefore.match(/@(\w*)$/);
    if (atMatch) {
      setMentionSearch(atMatch[1].toLowerCase());
      setShowMentionSuggestions(true);
    } else {
      setShowMentionSuggestions(false);
    }
  };

  const insertMention = (displayName: string) => {
    const textBefore = newComment.slice(0, mentionCursorPos);
    const atMatch = textBefore.match(/@(\w*)$/);
    if (atMatch) {
      const beforeAt = textBefore.slice(0, textBefore.lastIndexOf("@"));
      const afterAt = newComment.slice(mentionCursorPos);
      const mention = `@${displayName} `;
      setNewComment(beforeAt + mention + afterAt);
      setShowMentionSuggestions(false);
      // Focus and set cursor position
      setTimeout(() => {
        if (inputRef.current) {
          const newPos = beforeAt.length + mention.length;
          inputRef.current.focus();
          inputRef.current.setSelectionRange(newPos, newPos);
        }
      }, 0);
    }
  };

  const filteredUsers = users.filter(
    (u) =>
      u.display_name?.toLowerCase().includes(mentionSearch) ||
      u.email.toLowerCase().includes(mentionSearch),
  );

  // ── Submit comment ──────────────────────────────────────────────
  const handleSubmit = useCallback(async () => {
    if (!newComment.trim() || submitting) return;
    setSubmitting(true);
    try {
      await createComment(incidentId, newComment.trim(), replyTo || undefined);
      setNewComment("");
      setReplyTo(null);
      await fetchComments();
      onRefresh?.();
    } catch {
      // silently fail
    } finally {
      setSubmitting(false);
    }
  }, [newComment, incidentId, replyTo, submitting, fetchComments, onRefresh]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  // ── Delete comment ──────────────────────────────────────────────
  const handleDelete = useCallback(async (commentId: string) => {
    setDeleting(commentId);
    try {
      await deleteComment(commentId);
      await fetchComments();
    } catch {
      // silently fail
    } finally {
      setDeleting(null);
    }
  }, [fetchComments]);

  // ── Threaded rendering ──────────────────────────────────────────
  const topLevelComments = comments.filter((c) => !c.parent_comment_id);
  const getReplies = (parentId: string) =>
    comments.filter((c) => c.parent_comment_id === parentId);

  const toggleReplies = (commentId: string) => {
    setExpandedReplies((prev) => {
      const next = new Set(prev);
      if (next.has(commentId)) next.delete(commentId);
      else next.add(commentId);
      return next;
    });
  };

  const renderComment = (comment: CommentResponse, isReply = false) => {
    const replies = getReplies(comment.id);
    const hasReplies = replies.length > 0;
    const isExpanded = expandedReplies.has(comment.id);
    const canDelete = user?.id === comment.author_id || user?.role === "admin";

    return (
      <div
        key={comment.id}
        className={`group ${isReply ? "ml-8 border-l border-soc-700/30 pl-4" : ""}`}
      >
        <div className="flex gap-2.5 py-2.5">
          {/* Avatar */}
          <div className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-soc-600 to-soc-700 text-[10px] font-medium text-soc-300">
            {comment.author_display_name
              ? getInitials(comment.author_display_name)
              : <User className="h-3.5 w-3.5" />}
          </div>

          {/* Content */}
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-soc-200">
                {comment.author_display_name || "Unknown"}
              </span>
              <span className="text-[10px] text-soc-500">
                {formatTimeAgo(comment.created_at.toString())}
              </span>
              {canDelete && !comment.is_deleted && (
                <button
                  onClick={() => handleDelete(comment.id)}
                  disabled={deleting === comment.id}
                  className="ml-auto opacity-0 group-hover:opacity-100 rounded p-0.5 text-soc-500 hover:text-red-400 transition-all"
                >
                  {deleting === comment.id ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Trash2 className="h-3 w-3" />
                  )}
                </button>
              )}
            </div>

            {comment.is_deleted ? (
              <p className="mt-0.5 text-xs italic text-soc-500">[deleted]</p>
            ) : (
              <div className="mt-0.5">
                <p className="text-xs leading-relaxed text-soc-300 whitespace-pre-wrap break-words">
                  {comment.content}
                </p>
              </div>
            )}

            {/* Reply button */}
            {!comment.is_deleted && !isReply && (
              <button
                onClick={() => {
                  setReplyTo(replyTo === comment.id ? null : comment.id);
                  setTimeout(() => inputRef.current?.focus(), 100);
                }}
                className="mt-1 text-[10px] font-medium text-soc-500 hover:text-blue-400 transition-colors"
              >
                Reply
              </button>
            )}

            {/* Toggle replies */}
            {hasReplies && (
              <button
                onClick={() => toggleReplies(comment.id)}
                className="mt-1 flex items-center gap-1 text-[10px] font-medium text-soc-500 hover:text-soc-300 transition-colors"
              >
                {isExpanded ? (
                  <ChevronDown className="h-3 w-3" />
                ) : (
                  <ChevronRight className="h-3 w-3" />
                )}
                {replies.length} {replies.length === 1 ? "reply" : "replies"}
              </button>
            )}
          </div>
        </div>

        {/* Nested replies */}
        {hasReplies && isExpanded && (
          <div className="space-y-1">
            {replies.map((reply) => renderComment(reply, true))}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="flex h-full flex-col">
      {/* Header */}
      <div className="border-b border-soc-700/50 px-4 py-3">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-cyan-400" />
          <h3 className="text-xs font-semibold text-soc-100">Comments</h3>
          <span className="rounded-full bg-soc-700/60 px-2 py-0.5 text-xs text-soc-400">
            {total}
          </span>
        </div>
      </div>

      {/* Comment list */}
      <div className="flex-1 overflow-y-auto divide-y divide-soc-700/20">
        {loading ? (
          <div className="flex items-center justify-center py-8">
            <Loader2 className="h-5 w-5 animate-spin text-soc-500" />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center py-8 text-center px-4">
            <AlertCircle className="mb-2 h-6 w-6 text-red-500/60" />
            <p className="text-xs text-red-400/70">{error}</p>
          </div>
        ) : comments.length === 0 ? (
          <div className="flex flex-col items-center py-8 text-center px-4">
            <MessageSquare className="mb-2 h-6 w-6 text-soc-600" />
            <p className="text-xs text-soc-500">No comments yet</p>
            <p className="mt-1 text-[10px] text-soc-600">
              Use @mentions to notify team members
            </p>
          </div>
        ) : (
          <div className="px-4 py-1">
            {topLevelComments.map((c) => renderComment(c))}
          </div>
        )}
      </div>

      {/* Reply indicator */}
      {replyTo && (
        <div className="flex items-center gap-2 border-t border-soc-700/30 bg-soc-800/60 px-4 py-1.5">
          <ChevronRight className="h-3 w-3 text-blue-400" />
          <span className="text-[10px] text-soc-500 flex-1">Replying to a comment</span>
          <button
            onClick={() => setReplyTo(null)}
            className="text-soc-500 hover:text-soc-300"
          >
            <Trash2 className="h-3 w-3" />
          </button>
        </div>
      )}

      {/* Input area */}
      <div className="border-t border-soc-700/30 px-4 py-3">
        <div className="relative">
          <textarea
            ref={inputRef}
            value={newComment}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            placeholder="Write a comment... Use @ to mention someone"
            rows={2}
            className="w-full resize-none rounded-lg border border-soc-700/50 bg-soc-800/60 px-3 py-2 pr-10 text-xs text-soc-200 placeholder-soc-500 outline-none transition-colors focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/20"
            disabled={submitting}
          />

          {/* Send button */}
          <button
            onClick={handleSubmit}
            disabled={!newComment.trim() || submitting}
            className="absolute right-2 bottom-2 rounded-lg p-1.5 text-soc-500 transition-colors hover:text-blue-400 disabled:opacity-30 disabled:cursor-not-allowed"
          >
            {submitting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
          </button>

          {/* @mention suggestions */}
          {showMentionSuggestions && filteredUsers.length > 0 && (
            <div className="absolute bottom-full left-0 right-0 mb-1 mx-2 glass-panel rounded-xl border border-soc-700/50 overflow-hidden shadow-xl">
              <div className="max-h-32 overflow-y-auto">
                {filteredUsers.slice(0, 6).map((u) => (
                  <button
                    key={u.id}
                    onClick={() => insertMention(u.display_name || u.email.split("@")[0])}
                    className="flex w-full items-center gap-2 px-3 py-2 text-xs text-soc-300 transition-colors hover:bg-soc-700/30"
                  >
                    <AtSign className="h-3 w-3 text-soc-500" />
                    <span className="font-medium">{u.display_name || u.email}</span>
                    <span className="text-[10px] text-soc-500 ml-auto">{u.role}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
        <p className="mt-1 text-[10px] text-soc-600">
          Press Enter to send, Shift+Enter for new line
        </p>
      </div>
    </div>
  );
}
