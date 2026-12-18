export type ListKind = "collection" | "wishlist" | "priority" | "substitution" | "custom";
export type CardStatus = "owned" | "wanted";
export type Condition = "NM" | "LP" | "MP" | "HP" | "DMG";
export type ResolutionStatus = "pending" | "resolved" | "ambiguous" | "not_found" | "manual";

export interface ListSummary {
  id: number;
  name: string;
  slug: string;
  kind: ListKind;
  icon: string | null;
  color: string | null;
  description: string | null;
  collection_id: number | null;
  /** só coleções: faixa da Pokédex ("1-151, 25") cujos números sem carta viram espaços vazios */
  dex_slots?: string | null;
  position: number;
  source_file: string | null;
  count: number;
  have_count: number;
  to_print_count?: number;
  pending_count?: number;
  value_total?: number;
  value_missing?: number;
  paid_total?: number;
  covers?: string[];
}

export interface OnlinePrice {
  cardmarket_avg: number | null;
  cardmarket_trend: number | null;
  cardmarket_low: number | null;
  tcgplayer_market: number | null;
  tcgplayer_low: number | null;
  tcgplayer_variant: string | null;
  updated: string | null;
}

export interface Card {
  id: number;
  list_id: number;
  list_name: string | null;
  list_kind: ListKind | null;
  position: number;
  raw_name: string;
  pokedex_number: number | null;
  display_name: string;
  pokemon_name: string | null;
  variant_tags: string[];
  card_number: string | null;
  printed_total: string | null;
  number_full: string | null;
  set_alias: string | null;
  set_name_raw: string | null;
  set_id: string | null;
  set_name: string | null;
  set_code: string | null;
  lang?: string;
  name_local?: string | null;
  set_logo: string | null;
  status: CardStatus;
  to_print: boolean;
  in_collection: boolean;
  /** cópias na(s) coleção(ões) que valem para esta lista */
  copies: number;
  condition: Condition | null;
  language: string | null;
  finish: string | null;
  grade_company: string | null;
  grade: string | null;
  acquired_at: string | null;
  acquired_from: string | null;
  price_min: number | null;
  price_avg: number | null;
  price_max: number | null;
  price_ref: number | null;
  price_currency: string | null;
  price_raw_note: string | null;
  paid_price: number | null;
  notes: string | null;
  owned_hint: string | null;
  owned_ref: { id: number; list_id: number; display_name: string; number_full: string; image_url: string | null } | null;
  resolution_status: ResolutionStatus;
  confidence: number | null;
  candidates_count: number;
  parse_warnings: string[];
  image_url: string | null;
  image_source: string | null;
  has_custom_image: boolean;
  catalog: {
    id: string;
    name_en: string;
    name_pt: string | null;
    local_id: string;
    rarity: string | null;
    dex_ids: number[] | null;
    online_price: OnlinePrice | null;
  } | null;
  candidates?: Candidate[];
  added_to_collection?: boolean;
}

export interface Candidate {
  card_id: string;
  name: string;
  name_en?: string;
  set_id: string;
  set_name: string | null;
  set_code: string | null;
  lang?: string;
  name_local?: string | null;
  local_id: string;
  printed_total: number | null;
  score?: number;
  image: string | null;
  rarity?: string | null;
  release_date?: string | null;
  selected?: boolean;
}

export interface ListDetail {
  list: ListSummary;
  cards: Card[];
}

export interface Job {
  id: string;
  kind: string;
  label: string;
  status: "queued" | "running" | "done" | "error";
  step: string;
  total: number;
  done: number;
  message: string;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  step_started_at: string | null;
  history: { step: string; done: number; total: number }[];
  meta: { list_ids?: number[]; added?: number };
}

export interface CatalogResult {
  id: string;
  name: string;
  name_en: string;
  name_pt: string | null;
  set_id: string;
  set_name: string;
  set_code: string | null;
  lang?: string;
  name_local?: string | null;
  series: string | null;
  release_date: string | null;
  local_id: string;
  printed_total: number | null;
  rarity: string | null;
  dex_ids: number[] | null;
  image: string | null;
  image_local: boolean;
}

export interface SetInfo {
  id: string;
  code: string | null;
  name: string;
  name_en: string;
  series: string | null;
  release_date: string | null;
  printed_total: number | null;
  total: number | null;
  logo: string | null;
  aliases: { alias: string; source: string; note: string | null }[];
  used_by: number;
}

export interface PrintConfig {
  grid: "2x2" | "2x3" | "2x4" | "3x3" | "3x4" | "4x4";
  size_mode: "real" | "fit";
  gap_mm: number;
  margin_mm: number;
  crop_marks: boolean;
  cut_lines: boolean;
  footer: boolean;
  footer_price: boolean;
  footer_set: boolean;
}

export interface PrintLayout {
  page: { width: number; height: number };
  card: { width: number; height: number };
  grid: { cols: number; rows: number; x: number; y: number; width: number; height: number };
  gap: number;
  size_mode: "real" | "fit";
  per_page: number;
  slots: { x: number; y: number }[];
  marks: { x1: number; y1: number; x2: number; y2: number }[];
  outline: [number, number][];
  warnings: string[];
}

export interface Stats {
  lists: number;
  cards: number;
  resolution: Record<string, number>;
  sets: number;
  catalog_cards: number;
  images: number;
  last_sync: string | null;
}

export interface Me {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user";
  must_change_password: boolean;
  favorites: number[];
  accent_type: string | null;
}

export interface AdminUser {
  id: number;
  name: string;
  email: string;
  role: "admin" | "user";
  is_active: boolean;
  must_change_password: boolean;
  ai_daily_limit: number | null;
  last_login_at: string | null;
  created_at: string | null;
  lists: number;
  cards: number;
  temporary_password?: string;
}

export type AiProvider = "google" | "anthropic";

export interface AiFeatureConfig {
  provider: AiProvider;
  model: string;
  credential_id: number | null;
}

export interface AiConfig {
  paused: boolean;
  daily_limit: number;
  features: Record<string, AiFeatureConfig>;
}

export interface AiCredential {
  id: number;
  provider: AiProvider;
  label: string;
  key_hint: string;
  status: "untested" | "ok" | "error";
  status_message: string | null;
  last_tested_at: string | null;
  created_at: string | null;
}

export interface AiAdmin {
  config: AiConfig;
  features: Record<string, string>;
  providers: Record<AiProvider, { name: string; default_model: string; suggestions: string[]; env_key: boolean }>;
  credentials: AiCredential[];
}

export interface AiUsageRow {
  calls: number;
  errors: number;
  input_tokens: number;
  output_tokens: number;
  user_id?: number | null;
  name?: string;
  feature?: string;
  provider?: string;
  model?: string;
}

export interface AiUsage {
  days: number;
  totals: AiUsageRow;
  by_user: AiUsageRow[];
  by_feature: AiUsageRow[];
  by_model: AiUsageRow[];
  recent_errors: { created_at: string; user: string; feature: string; provider: string; model: string; reason: string | null; code: number | null }[];
}

export interface AiStatus {
  paused: boolean;
  daily_limit: number;
  used_today: number;
  remaining: number;
  features: Record<string, { provider: AiProvider; provider_name: string; data_notice: boolean; ready: boolean; problem: string | null }>;
}

export type PhotoFilter = "none" | "vivid" | "bw" | "sepia" | "vintage" | "seventies" | "lomo" | "warm" | "cool" | "high_contrast";

export type PhotoOrnament =
  | "none"
  | "confetti"
  | "balloons"
  | "hearts"
  | "rings"
  | "cap"
  | "stars"
  | "snow"
  | "bunting"
  | "paws"
  | "flowers"
  | "eggs";

export interface PhotoCell {
  x: number;
  y: number;
  w: number;
  h: number;
  angle: number;
}

/** Campos marcados como opcionais podem faltar em estilos salvos antes dos grupos e das montagens. */
export interface PhotoStyle {
  id: string;
  group?: string;
  name: string;
  description: string;
  width_mm: number;
  height_mm: number;
  shape: "rect" | "rounded" | "circle" | "heart" | "hexagon" | "star" | "stamp";
  corner_mm: number;
  frame_top: number;
  frame_right: number;
  frame_bottom: number;
  frame_left: number;
  frame_color: string;
  pattern?: "none" | "dots" | "grid" | "stripes";
  pattern_color?: string;
  ornament?: PhotoOrnament;
  ornament_colors?: string[];
  ornament_density?: number;
  outline_mm?: number;
  outline_color?: string;
  inner_line_mm?: number;
  inner_line_color?: string;
  decor?: "none" | "film" | "tape";
  fit: "cover" | "contain";
  filter: PhotoFilter;
  grain: number;
  vignette: number;
  caption: "none" | "text" | "filename" | "title";
  title_text?: string;
  caption_font: "hand" | "sans" | "serif";
  caption_size_mm: number;
  caption_color: string;
  photos_per_piece: number;
  cells?: PhotoCell[];
  cell_shape?: "rect" | "rounded" | "circle";
  cell_border_mm?: number;
  cell_border_bottom_mm?: number;
  cell_border_color?: string;
  cell_shadow?: boolean;
  cell_captions?: boolean;
  cell_corners?: boolean;
  cell_corner_color?: string;
  cell_tape?: boolean;
  cell_gap_mm: number;
  gap_mm: number;
  margin_mm: number;
  cut: "marks" | "lines" | "none";
  rotate_to_fit: boolean;
  per_page?: number;
}

export interface PhotoItem {
  photo_id: string;
  copies: number;
  rotate: 0 | 90 | 180 | 270;
  zoom: number;
  offset_x: number;
  offset_y: number;
  caption: string;
}

export interface PhotoMeta {
  id: string;
  name: string;
  width: number;
  height: number;
}

export interface PhotoLayout {
  piece: { width: number; height: number };
  rotated: boolean;
  per_page: number;
  slots: { x: number; y: number }[];
  marks: { x1: number; y1: number; x2: number; y2: number }[];
  outline: [number, number][];
  warnings: string[];
}

export interface Generation {
  gen: number;
  region: string;
  first: number;
  last: number;
}

export interface SpeciesInfo {
  dex: number;
  name: string | null;
  generation: number;
  sprite: string | null;
}

export interface SpeciesData {
  generations: Generation[];
  species: SpeciesInfo[];
}

/** espaço vazio do fichário: número da Pokédex sem nenhuma carta na coleção */
export interface DexSlot {
  slot: true;
  dex: number;
  name: string | null;
  sprite: string | null;
}

export type TasteStyle = "illustration" | "fullart" | "ex" | "shiny" | "holo";
export type TasteEra = "classic" | "middle" | "modern";

export interface Taste {
  favorites: number[];
  generations: number[];
  types: string[];
  styles: TasteStyle[];
  japanese: "no" | "also" | "only";
  eras: TasteEra[];
  budget: "low" | "mid" | "high" | "any";
  size: "small" | "medium" | "large";
  legendary: boolean;
  accent_from_favorite: boolean;
}

export interface Suggestion {
  key: string;
  title: string;
  reason: string;
  sprites: { dex: number; sprite: string | null }[];
  count: number;
  owned: number;
  dex_slots: string | null;
  price_eur: number | null;
  priced: number;
  cards: CatalogResult[];
}
