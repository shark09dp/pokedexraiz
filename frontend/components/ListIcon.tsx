import { Flame, Heart, Library, List, Repeat, Sparkles, Star, type LucideIcon } from "lucide-react";

const ICONS: Record<string, LucideIcon> = {
  heart: Heart,
  sparkles: Sparkles,
  library: Library,
  flame: Flame,
  repeat: Repeat,
  list: List,
  star: Star,
};

export const LIST_ICON_NAMES = Object.keys(ICONS);

export function ListIcon({ name, className }: { name: string | null | undefined; className?: string }) {
  const Icon = ICONS[name ?? "list"] ?? List;
  return <Icon className={className} />;
}
