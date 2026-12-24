import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle, Brain, Clock, Hash, MessagesSquare, Pencil, Plus, RefreshCw, Send, Trash2, UserPlus, Users,
} from "lucide-react";
import { api, ApiError } from "../api";
import { useI18n } from "../i18n";
import type { BotInfo, RoomDetail, RoomMemory, RoomMessage, RoomSummary } from "../types";
import { formatPreviewTime } from "../lib/previews";
import { ErrorState, Modal, SkeletonCards, Spinner } from "../components/ui";
import IconTile from "../components/IconTile";

type Notify = (msg: string, isError?: boolean) => void;
const MAX_MEMBERS = 20;
const MAX_MESSAGE = 4000;

function normalizeRoom(raw: unknown): RoomSummary | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    title: typeof item.title === "string" ? item.title : "",
    revision: Number.isFinite(Number(item.revision)) ? Number(item.revision) : 0,
    members: Array.isArray(item.members) ? item.members.filter((m): m is string => typeof m === "string") : [],
    member_details: Array.isArray(item.member_details)
      ? item.member_details.filter((entry): entry is Record<string, unknown> => Boolean(entry && typeof entry === "object"))
        .map((entry) => ({ bot_id: String(entry.bot_id || ""), role: String(entry.role || "member"), joined_at: Number(entry.joined_at) || 0 }))
      : undefined,
    created_at: Number(item.created_at) || 0,
    updated_at: Number(item.updated_at) || 0,
    memory_count: Number.isFinite(Number(item.memory_count)) ? Number(item.memory_count) : undefined,
    message_count: Number.isFinite(Number(item.message_count)) ? Number(item.message_count) : undefined,
    last_message_at: item.last_message_at === null || item.last_message_at === undefined ? null : Number(item.last_message_at) || 0,
  };
}

function normalizeMessage(raw: unknown): RoomMessage | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    room_id: Number.isFinite(Number(item.room_id)) ? Number(item.room_id) : undefined,
    sender_type: typeof item.sender_type === "string" ? item.sender_type : "system",
    sender_id: typeof item.sender_id === "string" ? item.sender_id : "",
    content: typeof item.content === "string" ? item.content : "",
    mentions: Array.isArray(item.mentions) ? item.mentions.filter((m): m is string => typeof m === "string") : [],
    created_at: Number(item.created_at) || 0,
  };
}

function normalizeMemory(raw: unknown): RoomMemory | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const id = Number(item.id);
  if (!Number.isFinite(id)) return null;
  return {
    id,
    room_id: Number.isFinite(Number(item.room_id)) ? Number(item.room_id) : undefined,
    content: typeof item.content === "string" ? item.content : "",
    kind: typeof item.kind === "string" ? item.kind : "fact",
    tags: typeof item.tags === "string" ? item.tags : "",
    created_by: typeof item.created_by === "string" ? item.created_by : "user",
    created_at: Number(item.created_at) || 0,
  };
}

function normalizeDetail(raw: unknown): RoomDetail | null {
  const base = normalizeRoom(raw);
  if (!base) return null;
  const item = raw as Record<string, unknown>;
  return {
    ...base,
    memory: Array.isArray(item.memory) ? item.memory.map(normalizeMemory).filter((m): m is RoomMemory => m !== null) : [],
    messages: Array.isArray(item.messages) ? item.messages.map(normalizeMessage).filter((m): m is RoomMessage => m !== null) : [],
  };
}

function isConflict(error: unknown): boolean {
  return (error instanceof ApiError && error.status === 409) || /revision|conflict/i.test(String((error as Error)?.message || ""));
}

export default function RoomsPanel({
  bots, activeRoomId, onActiveRoomChange, createSignal = 0, onRoomsChanged, notify,
}: {
  bots: BotInfo[];
  activeRoomId: number | null;
  onActiveRoomChange: (id: number | null) => void;
  createSignal?: number;
  onRoomsChanged?: (rooms: RoomSummary[]) => void;
  notify: Notify;
}) {
  const { t, lang } = useI18n();
  const uid = useId();
  const tRef = useRef(t);
  tRef.current = t;
  const onRoomsChangedRef = useRef(onRoomsChanged);
  onRoomsChangedRef.current = onRoomsChanged;
  const createSignalRef = useRef(createSignal);
  const listReqRef = useRef(0);
  const detailReqRef = useRef(0);

  const [rooms, setRooms] = useState<RoomSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [detail, setDetail] = useState<RoomDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [actionError, setActionError] = useState("");
  const [conflictNotice, setConflictNotice] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  const [createOpen, setCreateOpen] = useState(false);
  const [createTitle, setCreateTitle] = useState("");
  const [createMembers, setCreateMembers] = useState<string[]>([]);
  const [createError, setCreateError] = useState("");
  const [createFieldError, setCreateFieldError] = useState("");
  const [creating, setCreating] = useState(false);

  const [renameOpen, setRenameOpen] = useState(false);
  const [renameTitle, setRenameTitle] = useState("");
  const [renameError, setRenameError] = useState("");
  const [renaming, setRenaming] = useState(false);

  const [addMemberId, setAddMemberId] = useState("");
  const [memberBusy, setMemberBusy] = useState(false);
  const [messageText, setMessageText] = useState("");
  const [messageFieldError, setMessageFieldError] = useState("");
  const [sending, setSending] = useState(false);
  const [unmatched, setUnmatched] = useState<string[]>([]);

  const [memoryContent, setMemoryContent] = useState("");
  const [memoryKind, setMemoryKind] = useState("fact");
  const [memoryTags, setMemoryTags] = useState("");
  const [memoryFieldError, setMemoryFieldError] = useState("");
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryDeleteTarget, setMemoryDeleteTarget] = useState<RoomMemory | null>(null);
  const [memoryDeleteBusy, setMemoryDeleteBusy] = useState(false);
  const [memoryDeleteError, setMemoryDeleteError] = useState("");

  const botName = useCallback((id: string) => {
    const bot = bots.find((item) => item.id === id || item.slug === id);
    return bot?.name || id || "—";
  }, [bots]);

  const loadRooms = useCallback(async (silent = false) => {
    if (typeof api.rooms !== "function") return;
    const requestId = ++listReqRef.current;
    if (!silent) setListLoading(true);
    if (!silent) setListError("");
    try {
      const res = await api.rooms();
      if (requestId !== listReqRef.current) return;
      const list = Array.isArray(res?.rooms) ? res.rooms.map(normalizeRoom).filter((room): room is RoomSummary => room !== null) : [];
      setRooms(list);
      onRoomsChangedRef.current?.(list);
    } catch (error) {
      if (requestId !== listReqRef.current) return;
      if (!silent) setListError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === listReqRef.current) setListLoading(false);
    }
  }, []);

  const loadDetail = useCallback(async (roomId: number, silent = false) => {
    if (typeof api.room !== "function") return;
    const requestId = ++detailReqRef.current;
    if (!silent) setDetailLoading(true);
    if (!silent) setDetailError("");
    try {
      const res = await api.room(roomId);
      if (requestId !== detailReqRef.current) return;
      const rawRoom = res?.room as unknown as Record<string, unknown> | undefined;
      const next = normalizeDetail(res?.room);
      if (next) {
        const needMessages = !Array.isArray(rawRoom?.messages) && typeof api.roomMessages === "function";
        const needMemory = !Array.isArray(rawRoom?.memory) && typeof api.roomMemory === "function";
        let messages = next.messages;
        let memory = next.memory;
        if (needMessages || needMemory) {
          const [messagesRes, memoryRes] = await Promise.all([
            needMessages ? api.roomMessages(roomId) : Promise.resolve(null),
            needMemory ? api.roomMemory(roomId) : Promise.resolve(null),
          ]);
          if (requestId !== detailReqRef.current) return;
          if (needMessages && Array.isArray((messagesRes as { messages?: unknown } | null)?.messages)) {
            messages = ((messagesRes as { messages: unknown[] }).messages || []).map(normalizeMessage).filter((m): m is RoomMessage => m !== null);
          }
          if (needMemory && Array.isArray((memoryRes as { memory?: unknown } | null)?.memory)) {
            memory = ((memoryRes as { memory: unknown[] }).memory || []).map(normalizeMemory).filter((m): m is RoomMemory => m !== null);
          }
        }
        const merged: RoomDetail = { ...next, messages, memory };
        setDetail(merged);
        setRooms((prev) => prev.map((room) => room.id === merged.id ? { ...room, ...merged } : room));
      } else {
        setDetail(null);
      }
    } catch (error) {
      if (requestId !== detailReqRef.current) return;
      if (!silent) setDetailError((error as Error).message || tRef.current("errorOccurred"));
    } finally {
      if (requestId === detailReqRef.current) setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRooms();
    const timer = window.setInterval(() => {
      if (!document.hidden) void loadRooms(true);
    }, 8000);
    return () => {
      listReqRef.current += 1;
      window.clearInterval(timer);
    };
  }, [loadRooms]);

  useEffect(() => {
    if (activeRoomId === null) {
      detailReqRef.current += 1;
      setDetail(null);
      setDetailError("");
      setDetailLoading(false);
      return;
    }
    setActionError("");
    setConflictNotice("");
    setUnmatched([]);
    setMemoryDeleteTarget(null);
    void loadDetail(activeRoomId);
    const timer = window.setInterval(() => {
      if (!document.hidden) void loadDetail(activeRoomId, true);
    }, 4000);
    return () => {
      detailReqRef.current += 1;
      window.clearInterval(timer);
    };
  }, [activeRoomId, reloadTick, loadDetail]);

  useEffect(() => {
    if (createSignal === createSignalRef.current) return;
    createSignalRef.current = createSignal;
    setCreateTitle("");
    setCreateMembers([]);
    setCreateError("");
    setCreateFieldError("");
    setCreateOpen(true);
  }, [createSignal]);

  const handleConflict = async (error: unknown, fallback: string) => {
    const message = (error as Error).message || fallback;
    if (isConflict(error)) {
      setConflictNotice(`${tRef.current("roomRevisionConflict")} (${message})`);
      setActionError("");
      if (activeRoomId !== null) await loadDetail(activeRoomId, true);
      await loadRooms(true);
    } else {
      setActionError(message);
      notify?.(message, true);
    }
  };

  const submitCreate = async (event?: FormEvent) => {
    event?.preventDefault();
    if (creating) return;
    const title = createTitle.trim();
    if (!title) {
      setCreateFieldError(t("roomTitleRequired"));
      return;
    }
    if (title.length > 200) {
      setCreateFieldError(t("roomTitleTooLong"));
      return;
    }
    if (createMembers.length > MAX_MEMBERS) {
      setCreateFieldError(t("roomMembersHint"));
      return;
    }
    setCreateFieldError("");
    setCreateError("");
    setCreating(true);
    try {
      if (typeof api.createRoom !== "function") throw new Error(t("errorOccurred"));
      const res = await api.createRoom({ title, member_ids: createMembers });
      const room = normalizeRoom(res?.room);
      if (!room) throw new Error(t("errorOccurred"));
      setRooms((prev) => {
        const next = [room, ...prev.filter((item) => item.id !== room.id)];
        onRoomsChangedRef.current?.(next);
        return next;
      });
      setCreateOpen(false);
      setCreateTitle("");
      setCreateMembers([]);
      notify(t("roomCreatedToast"));
      onActiveRoomChange(room.id);
      await loadRooms(true);
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setCreateError(message);
      notify(message, true);
    } finally {
      setCreating(false);
    }
  };

  const submitRename = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!detail || renaming) return;
    const title = renameTitle.trim();
    if (!title) {
      setRenameError(t("roomTitleRequired"));
      return;
    }
    if (title.length > 200) {
      setRenameError(t("roomTitleTooLong"));
      return;
    }
    setRenaming(true);
    setRenameError("");
    try {
      if (typeof api.updateRoom !== "function") throw new Error(t("errorOccurred"));
      const res = await api.updateRoom(detail.id, { title, revision: detail.revision });
      const updated = normalizeRoom(res?.room);
      if (updated) {
        setDetail((prev) => prev ? { ...prev, ...updated } : prev);
        setRooms((prev) => {
          const next = prev.map((room) => room.id === updated.id ? { ...room, ...updated } : room);
          onRoomsChangedRef.current?.(next);
          return next;
        });
      }
      setRenameOpen(false);
      notify(t("saved"));
      await loadRooms(true);
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setRenameError(message);
      if (isConflict(error)) {
        setRenameOpen(false);
        await handleConflict(error, message);
      } else {
        notify(message, true);
      }
    } finally {
      setRenaming(false);
    }
  };

  const addMember = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!detail || memberBusy || !addMemberId) return;
    setMemberBusy(true);
    setActionError("");
    setConflictNotice("");
    try {
      if (typeof api.addRoomMember !== "function") throw new Error(t("errorOccurred"));
      const res = await api.addRoomMember(detail.id, { bot_id: addMemberId, revision: detail.revision });
      const updated = normalizeRoom(res?.room);
      if (updated) setDetail((prev) => prev ? { ...prev, ...updated } : prev);
      setAddMemberId("");
      notify(t("saved"));
      await loadRooms(true);
    } catch (error) {
      await handleConflict(error, t("errorOccurred"));
    } finally {
      setMemberBusy(false);
    }
  };

  const removeMember = async (botId: string) => {
    if (!detail || memberBusy) return;
    setMemberBusy(true);
    setActionError("");
    setConflictNotice("");
    try {
      if (typeof api.removeRoomMember !== "function") throw new Error(t("errorOccurred"));
      const res = await api.removeRoomMember(detail.id, botId, detail.revision);
      const updated = normalizeRoom(res?.room);
      if (updated) setDetail((prev) => prev ? { ...prev, ...updated } : prev);
      notify(t("saved"));
      await loadRooms(true);
    } catch (error) {
      await handleConflict(error, t("errorOccurred"));
    } finally {
      setMemberBusy(false);
    }
  };

  const submitMessage = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!detail || sending) return;
    const text = messageText.trim();
    if (!text) {
      setMessageFieldError(t("roomMessageRequired"));
      return;
    }
    if (text.length > MAX_MESSAGE) {
      setMessageFieldError(t("roomMessageTooLong"));
      return;
    }
    setMessageFieldError("");
    setActionError("");
    setUnmatched([]);
    setSending(true);
    try {
      if (typeof api.sendRoomMessage !== "function") throw new Error(t("errorOccurred"));
      const res = await api.sendRoomMessage(detail.id, { text, sender_type: "user", sender_id: "user" });
      const additions = [
        normalizeMessage(res?.message),
        ...(Array.isArray(res?.replies) ? res.replies.map(normalizeMessage) : []),
      ].filter((m): m is RoomMessage => m !== null);
      setDetail((prev) => {
        if (!prev) return prev;
        const byId = new Map<number, RoomMessage>();
        for (const msg of prev.messages || []) byId.set(msg.id, msg);
        for (const msg of additions) byId.set(msg.id, msg);
        const roomUpdate = normalizeRoom(res?.room);
        return {
          ...prev,
          ...(roomUpdate || {}),
          messages: Array.from(byId.values()).sort((a, b) => a.id - b.id),
        };
      });
      setMessageText("");
      setUnmatched(Array.isArray(res?.unmatched_mentions) ? res.unmatched_mentions.filter((x): x is string => typeof x === "string") : []);
      void loadRooms(true);
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setActionError(message);
      notify(message, true);
      if (isConflict(error)) void handleConflict(error, message);
    } finally {
      setSending(false);
    }
  };

  const submitMemory = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!detail || memoryBusy) return;
    const content = memoryContent.trim();
    if (!content) {
      setMemoryFieldError(t("roomMemoryContentRequired"));
      return;
    }
    setMemoryFieldError("");
    setActionError("");
    setMemoryBusy(true);
    try {
      if (typeof api.addRoomMemory !== "function") throw new Error(t("errorOccurred"));
      const res = await api.addRoomMemory(detail.id, {
        content, kind: memoryKind || "fact", tags: memoryTags.trim(), created_by: "user", confirm: true,
      });
      const memory = normalizeMemory(res?.memory);
      if (memory) {
        setDetail((prev) => prev ? { ...prev, memory: [memory, ...(prev.memory || [])] } : prev);
      }
      setMemoryContent("");
      setMemoryTags("");
      notify(t("roomMemoryAddedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setMemoryFieldError(message);
      notify(message, true);
    } finally {
      setMemoryBusy(false);
    }
  };

  const confirmDeleteMemory = async () => {
    if (!detail || !memoryDeleteTarget || memoryDeleteBusy) return;
    setMemoryDeleteBusy(true);
    setMemoryDeleteError("");
    try {
      if (typeof api.deleteRoomMemory !== "function") throw new Error(t("errorOccurred"));
      await api.deleteRoomMemory(detail.id, memoryDeleteTarget.id);
      setDetail((prev) => prev ? { ...prev, memory: (prev.memory || []).filter((item) => item.id !== memoryDeleteTarget.id) } : prev);
      setMemoryDeleteTarget(null);
      notify(t("roomMemoryDeletedToast"));
    } catch (error) {
      const message = (error as Error).message || t("errorOccurred");
      setMemoryDeleteError(message);
      notify(message, true);
    } finally {
      setMemoryDeleteBusy(false);
    }
  };

  const detailId = activeRoomId;
  const members = detail?.members || [];
  const memberDetails = detail?.member_details?.length
    ? detail.member_details
    : members.map((botId) => ({ bot_id: botId, role: "member", joined_at: 0 }));
  const candidateBots = bots.filter((bot) => !members.includes(bot.id));
  const mentionButton = (botId: string) => {
    const bot = bots.find((item) => item.id === botId);
    const token = bot?.slug || botId;
    setMessageText((prev) => `${prev}${prev && !prev.endsWith(" ") ? " " : ""}@${token} `);
  };

  return (
    <div className="panel-scroll">
      <div className="panel-inner rooms-inner">
        <div className="panel-head">
          <div className="panel-titles">
            <div className="learning-head-title">
              <IconTile icon={MessagesSquare} size={18} />
              <h1 className="panel-title" style={{ margin: 0 }}>{t("rooms")}</h1>
            </div>
            <p className="panel-sub" style={{ marginTop: "0.35rem" }}>{t("roomsSub")}</p>
          </div>
          <div className="panel-actions">
            <button type="button" className="btn" onClick={() => { void loadRooms(); void loadDetail(activeRoomId ?? 0, true); }} disabled={listLoading} aria-label={t("refresh")} title={t("refresh")}>
              {listLoading ? <Spinner /> : <RefreshCw size={15} aria-hidden="true" />} {t("refresh")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => { setCreateTitle(""); setCreateMembers([]); setCreateError(""); setCreateFieldError(""); setCreateOpen(true); }}
            >
              <Plus size={15} aria-hidden="true" /> {t("roomCreate")}
            </button>
          </div>
        </div>

        {listLoading && rooms.length === 0 ? (
          <SkeletonCards count={3} lines={2} />
        ) : listError && rooms.length === 0 ? (
          <ErrorState message={listError} onRetry={() => { void loadRooms(); }} />
        ) : rooms.length === 0 ? (
          <div className="empty-state">
            <IconTile icon={MessagesSquare} size={18} />
            <strong>{t("roomsEmpty")}</strong>
            <span>{t("roomsEmptyHint")}</span>
          </div>
        ) : (
          <div className="rooms-layout">
            <aside className="rooms-list" aria-label={t("rooms")}>
              {listError && <ErrorState message={listError} onRetry={() => { void loadRooms(); }} />}
              {rooms.map((room) => (
                <button
                  key={room.id}
                  type="button"
                  className={`card room-list-item ${room.id === activeRoomId ? "active" : ""}`.trim()}
                  onClick={() => onActiveRoomChange(room.id)}
                  aria-current={room.id === activeRoomId ? "true" : undefined}
                >
                  <span className="room-list-title" dir="auto"><Hash size={14} aria-hidden="true" /> {room.title}</span>
                  <span className="room-list-meta">
                    <span><Users size={12} aria-hidden="true" /> {room.members.length}</span>
                    {typeof room.message_count === "number" && <span><MessagesSquare size={12} aria-hidden="true" /> {room.message_count}</span>}
                    {typeof room.memory_count === "number" && <span><Brain size={12} aria-hidden="true" /> {room.memory_count}</span>}
                    <span className="badge mono" dir="ltr">r{room.revision}</span>
                  </span>
                </button>
              ))}
            </aside>

            <section className="rooms-detail" aria-label={t("rooms")}>
              {activeRoomId === null ? (
                <div className="empty-state">
                  <IconTile icon={MessagesSquare} size={18} />
                  <span>{t("roomSelectPrompt")}</span>
                </div>
              ) : detailLoading && !detail ? (
                <SkeletonCards count={2} lines={3} />
              ) : detailError && !detail ? (
                <ErrorState message={detailError} onRetry={() => { setReloadTick((v) => v + 1); }} />
              ) : detail && detailId !== null ? (
                <>
                  <div className="room-detail-head">
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <h2 className="room-detail-title" dir="auto">{detail.title}</h2>
                      <div className="details-badges">
                        <span className="badge mono" dir="ltr">revision {detail.revision}</span>
                        <span className="badge">{members.length}/{MAX_MEMBERS}</span>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm btn-icon"
                      onClick={() => { setRenameTitle(detail.title); setRenameError(""); setRenameOpen(true); }}
                      aria-label={`${t("edit")}: ${detail.title}`}
                      title={t("edit")}
                    >
                      <Pencil size={14} aria-hidden="true" />
                    </button>
                  </div>
                  {conflictNotice && (
                    <div className="inline-alert warn" role="alert">
                      <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <div className="grow"><span dir="auto">{conflictNotice}</span></div>
                    </div>
                  )}
                  {detailError && (
                    <ErrorState message={detailError} onRetry={() => { setReloadTick((v) => v + 1); }} />
                  )}
                  {actionError && (
                    <div className="inline-alert error" role="alert">
                      <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                      <div className="grow"><span dir="auto">{actionError}</span></div>
                    </div>
                  )}

                  <section className="card room-section" aria-labelledby={`${uid}-members-title`}>
                    <h3 id={`${uid}-members-title`} className="room-section-title"><Users size={16} aria-hidden="true" /> {t("roomMembersHeading")}</h3>
                    <div className="room-members-list">
                      {memberDetails.map((member) => (
                        <span key={member.bot_id} className="badge room-member-badge">
                          <bdi dir="auto">{botName(member.bot_id)}</bdi>
                          <bdi className="mono" dir="ltr">{member.bot_id}</bdi>
                          <button
                            type="button"
                            className="btn btn-ghost btn-icon btn-xs"
                            onClick={() => { void removeMember(member.bot_id); }}
                            disabled={memberBusy}
                            aria-label={`${t("roomRemoveMember")}: ${botName(member.bot_id)}`}
                            title={t("roomRemoveMember")}
                          >
                            <Trash2 size={12} aria-hidden="true" />
                          </button>
                        </span>
                      ))}
                    </div>
                    <form className="room-member-add" onSubmit={(event) => { void addMember(event); }}>
                      <label className="sr-only" htmlFor={`${uid}-add-member`}>{t("roomMemberAddLabel")}</label>
                      <select
                        id={`${uid}-add-member`}
                        className="select"
                        value={addMemberId}
                        onChange={(event) => setAddMemberId(event.target.value)}
                        disabled={memberBusy || candidatesOrNone(candidateBots)}
                      >
                        <option value="">{t("roomMemberAddLabel")}</option>
                        {candidateBots.map((bot) => (
                          <option key={bot.id} value={bot.id}>{bot.name} ({bot.id})</option>
                        ))}
                      </select>
                      <button type="submit" className="btn btn-sm" disabled={memberBusy || !addMemberId || members.length >= MAX_MEMBERS}>
                        {memberBusy ? <Spinner /> : <UserPlus size={14} aria-hidden="true" />} {t("roomMemberAddButton")}
                      </button>
                    </form>
                  </section>

                  <div className="room-columns">
                    <section className="card room-chat-card" aria-labelledby={`${uid}-messages-title`}>
                      <h3 id={`${uid}-messages-title`} className="room-section-title"><MessagesSquare size={16} aria-hidden="true" /> {t("roomMessagesHeading")}</h3>
                      <div className="room-messages" role="log" aria-live="off">
                        {(detail.messages || []).length === 0 ? (
                          <p className="details-empty">{t("roomMessagesEmpty")}</p>
                        ) : (detail.messages || []).map((message) => (
                          <article key={message.id} className={`room-message sender-${message.sender_type}`}>
                            <div className="room-message-head">
                              <strong>{message.sender_type === "user" ? t("you") : message.sender_type === "bot" ? botName(message.sender_id) : message.sender_id || "system"}</strong>
                              <span className="room-message-time"><Clock size={12} aria-hidden="true" /> {formatPreviewTime(message.created_at, lang)}</span>
                            </div>
                            <p className="room-message-content" dir="auto">{message.content}</p>
                            {(message.mentions || []).length > 0 && (
                              <div className="details-badges">
                                {(message.mentions || []).map((mention) => <span key={mention} className="badge badge-accent">@{botName(mention)}</span>)}
                              </div>
                            )}
                          </article>
                        ))}
                      </div>
                      {members.length > 0 && (
                        <div className="room-mention-chips" aria-label={t("roomMembersHeading")}>
                          {members.map((memberId) => (
                            <button key={memberId} type="button" className="btn btn-sm btn-ghost" onClick={() => mentionButton(memberId)}>
                              @{bots.find((b) => b.id === memberId)?.slug || memberId}
                            </button>
                          ))}
                        </div>
                      )}
                      <form className="room-composer" noValidate onSubmit={(event) => { void submitMessage(event); }}>
                        <label className="sr-only" htmlFor={`${uid}-room-message`}>{t("roomComposerPlaceholder")}</label>
                        <textarea
                          id={`${uid}-room-message`}
                          className="textarea"
                          style={{ minHeight: 64 }}
                          dir="auto"
                          value={messageText}
                          maxLength={MAX_MESSAGE}
                          disabled={sending}
                          placeholder={t("roomComposerPlaceholder")}
                          aria-invalid={Boolean(messageFieldError)}
                          onChange={(event) => { setMessageText(event.target.value); if (messageFieldError) setMessageFieldError(""); }}
                        />
                        {messageFieldError && <div className="field-error" role="alert">{messageFieldError}</div>}
                        {unmatched.length > 0 && (
                          <div className="inline-alert warn" role="note">
                            <AlertTriangle size={15} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                            <div className="grow"><span>{t("roomMentionUnmatched")} @{unmatched.join(", @")}</span></div>
                          </div>
                        )}
                        <div className="room-composer-actions">
                          <button type="submit" className="btn btn-primary btn-sm" disabled={sending}>
                            {sending ? <Spinner /> : <Send size={14} aria-hidden="true" />}
                            {sending ? t("roomSending") : t("roomSend")}
                          </button>
                        </div>
                      </form>
                    </section>

                    <section className="card room-memory-card" aria-labelledby={`${uid}-memory-title`}>
                      <h3 id={`${uid}-memory-title`} className="room-section-title"><Brain size={16} aria-hidden="true" /> {t("roomMemoryHeading")} <span className="badge">{detail.memory?.length || 0}</span></h3>
                      {(detail.memory || []).length === 0 ? (
                        <p className="details-empty">{t("roomMemoryEmpty")}</p>
                      ) : (
                        <ul className="room-memory-list">
                          {(detail.memory || []).map((item) => (
                            <li key={item.id} className="room-memory-item">
                              <div className="details-badges">
                                <span className="badge badge-accent">{item.kind === "preference" ? t("preference") : item.kind === "summary" ? t("summary") : t("fact")}</span>
                                {item.tags && <span className="badge">{item.tags}</span>}
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-icon btn-xs"
                                  onClick={() => { setMemoryDeleteError(""); setMemoryDeleteTarget(item); }}
                                  aria-label={`${t("roomMemoryDelete")}: ${item.content.slice(0, 40)}`}
                                  title={t("roomMemoryDelete")}
                                >
                                  <Trash2 size={12} aria-hidden="true" />
                                </button>
                              </div>
                              <p dir="auto" className="room-memory-content">{item.content}</p>
                              <span className="room-message-time">{formatPreviewTime(item.created_at, lang)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      <form className="room-memory-form" noValidate onSubmit={(event) => { void submitMemory(event); }}>
                        <p className="settings-field-hint" role="note">{t("roomMemoryConfirmHint")}</p>
                        <label className="label" htmlFor={`${uid}-room-memory-content`}>{t("roomMemoryContentLabel")}</label>
                        <textarea
                          id={`${uid}-room-memory-content`}
                          className="textarea"
                          style={{ minHeight: 62 }}
                          dir="auto"
                          value={memoryContent}
                          disabled={memoryBusy}
                          aria-invalid={Boolean(memoryFieldError)}
                          onChange={(event) => { setMemoryContent(event.target.value); if (memoryFieldError) setMemoryFieldError(""); }}
                        />
                        {memoryFieldError && <div className="field-error" role="alert" dir="auto">{memoryFieldError}</div>}
                        <div className="room-memory-row">
                          <div className="field">
                            <label className="label" htmlFor={`${uid}-room-memory-kind`}>{t("roomMemoryKindLabel")}</label>
                            <select
                              id={`${uid}-room-memory-kind`}
                              className="select"
                              value={memoryKind}
                              disabled={memoryBusy}
                              onChange={(event) => setMemoryKind(event.target.value)}
                            >
                              <option value="fact">{t("fact")}</option>
                              <option value="preference">{t("preference")}</option>
                              <option value="summary">{t("summary")}</option>
                            </select>
                          </div>
                          <div className="field">
                            <label className="label" htmlFor={`${uid}-room-memory-tags`}>{t("roomMemoryTagsLabel")}</label>
                            <input
                              id={`${uid}-room-memory-tags`}
                              className="input"
                              dir="auto"
                              value={memoryTags}
                              disabled={memoryBusy}
                              onChange={(event) => setMemoryTags(event.target.value)}
                            />
                          </div>
                        </div>
                        <button type="submit" className="btn btn-sm" disabled={memoryBusy}>
                          {memoryBusy ? <Spinner /> : <Plus size={14} aria-hidden="true" />} {t("roomMemoryAdd")}
                        </button>
                      </form>
                    </section>
                  </div>
                </>
              ) : null}
            </section>
          </div>
        )}

        <Modal open={createOpen} title={t("roomCreateTitle")} onClose={() => { if (!creating) setCreateOpen(false); }} maxWidth={520}>
          <form className="access-form" noValidate onSubmit={(event) => { void submitCreate(event); }}>
            <div className="field">
              <label className="label" htmlFor={`${uid}-create-title`}>{t("roomTitleLabel")}</label>
              <input
                id={`${uid}-create-title`}
                className="input"
                dir="auto"
                maxLength={200}
                data-autofocus
                value={createTitle}
                disabled={creating}
                aria-invalid={Boolean(createFieldError)}
                onChange={(event) => { setCreateTitle(event.target.value); if (createFieldError) setCreateFieldError(""); }}
              />
            </div>
            <div className="field">
              <span className="label">{t("roomMembersLabel")}</span>
              <p className="field-hint">{t("roomMembersHint")}</p>
              <div className="room-member-picker">
                {bots.map((bot) => {
                  const checked = createMembers.includes(bot.id);
                  return (
                    <label key={bot.id} className="access-check">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={creating || (!checked && createMembers.length >= MAX_MEMBERS)}
                        onChange={(event) => setCreateMembers((prev) => event.target.checked ? [...prev, bot.id] : prev.filter((id) => id !== bot.id))}
                      />
                      <span dir="auto">{bot.name}</span>
                    </label>
                  );
                })}
              </div>
            </div>
            {createFieldError && <div className="field-error" role="alert">{createFieldError}</div>}
            {createError && (
              <div className="inline-alert error" role="alert">
                <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow"><span dir="auto">{createError}</span></div>
              </div>
            )}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setCreateOpen(false)} disabled={creating}>{t("cancel")}</button>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                {creating ? <Spinner /> : <Plus size={15} aria-hidden="true" />}
                {creating ? t("roomCreating") : t("roomCreateSubmit")}
              </button>
            </div>
          </form>
        </Modal>

        <Modal open={renameOpen} title={`${t("edit")}: ${detail?.title || ""}`} onClose={() => { if (!renaming) setRenameOpen(false); }} maxWidth={420}>
          <form className="access-form" noValidate onSubmit={(event) => { void submitRename(event); }}>
            <div className="field">
              <label className="label" htmlFor={`${uid}-rename-title`}>{t("roomTitleLabel")}</label>
              <input
                id={`${uid}-rename-title`}
                className="input"
                dir="auto"
                maxLength={200}
                data-autofocus
                value={renameTitle}
                disabled={renaming}
                onChange={(event) => { setRenameTitle(event.target.value); if (renameError) setRenameError(""); }}
              />
            </div>
            {renameError && <div className="field-error" role="alert" dir="auto">{renameError}</div>}
            <div className="import-actions">
              <button type="button" className="btn" onClick={() => setRenameOpen(false)} disabled={renaming}>{t("cancel")}</button>
              <button type="submit" className="btn btn-primary" disabled={renaming}>
                {renaming ? <Spinner /> : null} {renaming ? t("saving") : t("save")}
              </button>
            </div>
          </form>
        </Modal>

        <Modal open={memoryDeleteTarget !== null} title={t("roomMemoryDeleteTitle")} onClose={() => { if (!memoryDeleteBusy) { setMemoryDeleteTarget(null); setMemoryDeleteError(""); } }} maxWidth={440}>
          {memoryDeleteTarget && (
            <div className="access-form">
              <div className="inline-alert warn" role="alert">
                <AlertTriangle size={17} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                <div className="grow">
                  <strong dir="auto">{memoryDeleteTarget.content}</strong>
                  <span>{t("roomMemoryDeleteConfirm")}</span>
                </div>
              </div>
              {memoryDeleteError && (
                <div className="inline-alert error" role="alert">
                  <AlertTriangle size={16} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
                  <div className="grow"><span dir="auto">{memoryDeleteError}</span></div>
                </div>
              )}
              <div className="import-actions">
                <button type="button" className="btn" onClick={() => { setMemoryDeleteTarget(null); setMemoryDeleteError(""); }} disabled={memoryDeleteBusy} data-autofocus>{t("cancel")}</button>
                <button type="button" className="btn btn-danger" onClick={() => { void confirmDeleteMemory(); }} disabled={memoryDeleteBusy}>
                  {memoryDeleteBusy ? <Spinner /> : <Trash2 size={15} aria-hidden="true" />} {t("roomMemoryDelete")}
                </button>
              </div>
            </div>
          )}
        </Modal>
      </div>
    </div>
  );
}

function candidatesOrNone(list: BotInfo[]): boolean {
  return list.length === 0;
}
