import { Bot, Plus } from "lucide-react";
import { useI18n } from "../i18n";
import type { BotInfo } from "../types";

interface Props {
  bots: BotInfo[];
  defaultBotId: string;
  /** null يعني البوت الافتراضي (السلوك القديم دون تمرير bot_id). */
  selectedBotId: string | null;
  disabled?: boolean;
  onSelect: (botId: string | null) => void;
  onNew: () => void;
}

export default function BotSwitcher({ bots, defaultBotId, selectedBotId, disabled = false, onSelect, onNew }: Props) {
  const { t } = useI18n();
  if (bots.length === 0) return null;

  const defaultBot = bots.find((bot) => bot.id === defaultBotId)
    || bots.find((bot) => bot.is_default)
    || bots[0];
  const defaultId = defaultBot.id;
  const others = bots.filter((bot) => bot.id !== defaultId);
  const validSelected = selectedBotId && selectedBotId !== defaultId && bots.some((bot) => bot.id === selectedBotId)
    ? selectedBotId
    : "";
  const defaultLabel = defaultBot.name || defaultBot.slug || defaultBot.id;

  return (
    <div className="bot-switcher">
      <Bot size={16} aria-hidden="true" />
      <select
        aria-label={t("botsSwitchLabel")}
        value={validSelected}
        disabled={disabled}
        onChange={(event) => onSelect(event.target.value ? event.target.value : null)}
      >
        <option value="">{defaultLabel} · {t("botsDefaultShort")}</option>
        {others.map((bot) => (
          <option key={bot.id} value={bot.id}>
            {bot.name || bot.slug || bot.id}{bot.slug ? ` (@${bot.slug})` : ""}
          </option>
        ))}
      </select>
      <button
        type="button"
        className="btn btn-ghost btn-sm bot-switcher-new"
        onClick={onNew}
        disabled={disabled}
        aria-label={t("botsNew")}
        title={t("botsNew")}
      >
        <Plus size={16} aria-hidden="true" />
        <span className="bot-switcher-new-label">{t("botsNew")}</span>
      </button>
    </div>
  );
}
