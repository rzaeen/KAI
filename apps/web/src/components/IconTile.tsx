import type { LucideIcon } from "lucide-react";

interface Props {
  icon: LucideIcon;
  /** أيقونات Lucide خطية بحجم 16 أو 18 فقط للحفاظ على اتساق النظام. */
  size?: 16 | 18;
  tone?: "accent" | "neutral";
  className?: string;
}

/** حاوية أيقونة موحدة للعناوين والتصنيفات وقوائم الاختيار. */
export default function IconTile({ icon: Icon, size = 18, tone = "accent", className = "" }: Props) {
  return (
    <span
      className={`icon-tile ${size === 16 ? "icon-tile-sm" : "icon-tile-md"} icon-tile-${tone} ${className}`.trim()}
      aria-hidden="true"
    >
      <Icon size={size} strokeWidth={1.8} />
    </span>
  );
}
