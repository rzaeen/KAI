import { useCallback, useEffect, useState } from "react";
import { Brain, Plus, Save, Search, Trash2, X } from "lucide-react";
import { api } from "../api";
import { useI18n } from "../i18n";
import type { MemoryItem } from "../types";
import { ErrorState, SkeletonCards, Spinner } from "../components/ui";

type Notify = (msg: string, isError?: boolean) => void;

export default function MemoryPanel({ notify }: { notify: Notify }) {
  const { t, dir } = useI18n();
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [kind, setKind] = useState<string>("");
  const [content, setContent] = useState("");
  const [newKind, setNewKind] = useState("fact");
  const [tags, setTags] = useState("");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MemoryItem[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveBusy, setSaveBusy] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const data = await api.memories(kind || undefined);
      setMemories(data.memories);
      setLoadError("");
    } catch (e) {
      setLoadError((e as Error).message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [kind]);

  useEffect(() => { load(); }, [load]);

  const add = async () => {
    if (!content.trim() || busy) return;
    setBusy(true);
    try {
      await api.addMemory(content.trim(), newKind, tags.trim());
      notify(t("memoryAdded"));
      setContent(""); setTags("");
      await load(true);
    } catch (e) {
      const msg = (e as Error).message;
      notify(msg.includes("secret") ? t("memorySecretBlocked") : msg, true);
    } finally { setBusy(false); }
  };

  const search = async () => {
    if (!query.trim()) { setResults(null); return; }
    if (searching) return;
    setSearching(true);
    try {
      const data = await api.searchMemories(query.trim());
      setResults(data.results);
    } catch (e) { notify((e as Error).message, true); }
    finally { setSearching(false); }
  };

  const saveEdit = async (id: number) => {
    if (!editText.trim() || saveBusy) return;
    setSaveBusy(true);
    try {
      await api.updateMemory(id, { content: editText.trim() });
      setEditing(null);
      await load(true);
      notify(t("saved"));
    } catch (e) { notify((e as Error).message, true); }
    finally { setSaveBusy(false); }
  };

  const remove = async (id: number) => {
    if (!window.confirm(t("deleteMemory") + "?")) return;
    try { await api.deleteMemory(id); await load(true); notify(t("saved")); } catch (e) { notify((e as Error).message, true); }
  };

  const list = results ?? memories;
  const kindLabel = (k: string) => k === "fact" ? t("fact") : k === "preference" ? t("preference") : k === "summary" ? t("summary") : k;

  return (
    <div className="panel-scroll">
      <div className="panel-inner">
        <h1 className="panel-title">{t("memory")}</h1>
        <p className="panel-sub">{t("tagline")}</p>

        <div className="card" style={{ marginBottom: "1.2rem", display: "grid", gap: "0.7rem" }}>
          <textarea className="textarea" style={{ minHeight: 70 }} dir="auto" placeholder={t("memoryPlaceholder")} value={content} onChange={(e) => setContent(e.target.value)} aria-label={t("memoryPlaceholder")} maxLength={4000} />
          <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", alignItems: "center" }}>
            <select className="select" style={{ width: "auto" }} value={newKind} onChange={(e) => setNewKind(e.target.value)} aria-label={t("memoryKind")}>
              <option value="fact">{t("fact")}</option>
              <option value="preference">{t("preference")}</option>
            </select>
            <input className="input" style={{ flex: 1, minWidth: 140 }} dir="auto" placeholder="tags" value={tags} onChange={(e) => setTags(e.target.value)} aria-label="tags" />
            <button type="button" className="btn btn-primary" disabled={busy || !content.trim()} onClick={add}>
              {busy ? <Spinner /> : <Plus size={15} aria-hidden="true" />} {t("addMemory")}
            </button>
          </div>
        </div>

        <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap", marginBottom: "1rem" }}>
          <div style={{ position: "relative", flex: 1, minWidth: 220 }}>
            <input
              className="input"
              style={{ paddingInlineStart: "2.1rem" }}
              placeholder={t("searchMemories")}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") search(); }}
              aria-label={t("searchMemories")}
              dir="auto"
            />
            <Search size={15} aria-hidden="true" style={{ position: "absolute", insetInlineStart: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-faint)", pointerEvents: "none" }} />
          </div>
          <button type="button" className="btn" onClick={search} disabled={searching || !query.trim()}>
            {searching && <Spinner />} {t("search")}
          </button>
          {results !== null && (
            <button type="button" className="btn btn-ghost" onClick={() => { setResults(null); setQuery(""); }}>
              <X size={14} aria-hidden="true" /> {t("cancel")}
            </button>
          )}
          <select className="select" style={{ width: "auto" }} value={kind} onChange={(e) => { setKind(e.target.value); setResults(null); }} aria-label={t("memoryKind")}>
            <option value="">{t("showAll")}</option>
            <option value="fact">{t("fact")}</option>
            <option value="preference">{t("preference")}</option>
          </select>
        </div>

        {loading && memories.length === 0 && results === null ? (
          <SkeletonCards count={3} lines={2} />
        ) : loadError && memories.length === 0 ? (
          <ErrorState message={loadError} onRetry={() => load()} />
        ) : results !== null && results.length === 0 ? (
          <div className="empty-state"><Search size={28} aria-hidden="true" />{t("noSearchResults")}</div>
        ) : list.length === 0 ? (
          <div className="empty-state"><Brain size={28} aria-hidden="true" /><strong>{t("noMemories")}</strong></div>
        ) : (
          <>
            {results !== null && (
              <div className="panel-sub" role="status" style={{ marginBottom: "0.6rem" }}>{t("searchResults")}: {results.length}</div>
            )}
            <div style={{ display: "grid", gap: "0.6rem" }}>
              {list.map((m) => (
                <div key={m.id} className="memory-card" dir="auto">
                  <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", flexWrap: "wrap" }} dir={dir}>
                    <Brain size={15} color="var(--accent)" aria-hidden="true" />
                    <span className="badge badge-accent">{kindLabel(m.kind)}</span>
                    {m.tags && <span className="badge">{m.tags}</span>}
                    <div style={{ flex: 1 }} />
                    {editing === m.id ? (
                      <>
                        <button type="button" className="btn btn-sm btn-primary" disabled={saveBusy || !editText.trim()} onClick={() => saveEdit(m.id)}>
                          {saveBusy ? <Spinner /> : <Save size={13} aria-hidden="true" />} {t("save")}
                        </button>
                        <button type="button" className="btn btn-sm" onClick={() => setEditing(null)} disabled={saveBusy}>{t("cancel")}</button>
                      </>
                    ) : (
                      <>
                        <button type="button" className="btn btn-sm" onClick={() => { setEditing(m.id); setEditText(m.content); }}>{t("edit")}</button>
                        <button type="button" className="btn btn-sm btn-danger" onClick={() => remove(m.id)} aria-label={`${t("deleteMemory")}: ${m.content.slice(0, 40)}`} title={t("deleteMemory")}>
                          <Trash2 size={13} aria-hidden="true" />
                        </button>
                      </>
                    )}
                  </div>
                  {editing === m.id ? (
                    <textarea className="textarea" style={{ minHeight: 70 }} dir="auto" value={editText} onChange={(e) => setEditText(e.target.value)} aria-label={t("edit")} disabled={saveBusy} />
                  ) : (
                    <div style={{ fontSize: "0.9rem", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{m.content}</div>
                  )}
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
