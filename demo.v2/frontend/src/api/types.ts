export type ColorKey =
  | 'hair_color'
  | 'eye_color'
  | 'skin_color'
  | 'top_color'
  | 'bottom_color'
  | 'shoes_color'
  | 'accessory_color';

export const COLOR_KEYS: ColorKey[] = [
  'hair_color',
  'eye_color',
  'skin_color',
  'top_color',
  'bottom_color',
  'shoes_color',
  'accessory_color',
];

export type Colors = Partial<Record<ColorKey, string | null>>;

/** art style: each style has its own rig, part set and renderer (PBR / anime toon) */
export type StyleKey = 'real' | 'chibi';

export interface PartsConfig {
  /** missing in data saved before styles existed → 'real' */
  style?: StyleKey;
  face: number;
  body: number;
  hair: number;
  accessories: [number, number];
  scale: number;
  colors: Colors;
}

export interface PresetItem {
  id: number;
  label: string;
  model_url: string | null;
  thumbnail_url: string | null;
}

export type CategoryKey = 'face' | 'body' | 'hair' | 'accessories_head' | 'accessories_face_body';

export interface StylePresets {
  key: StyleKey;
  label: string;
  /** 'pbr' = semi-realistic physical materials, 'toon' = MToon anime shading */
  render: 'pbr' | 'toon';
  /** character height at scale 1 (m), for camera framing */
  height: number;
  base_rig_url: string;
  categories: Record<CategoryKey, PresetItem[]>;
  default_colors: Colors;
  default_parts: Omit<PartsConfig, 'colors' | 'style'>;
}

export interface Presets {
  asset_version: string;
  draco_decoder_path: string;
  default_style: StyleKey;
  style_order: StyleKey[];
  styles: Record<StyleKey, StylePresets>;
}

export const styleOf = (cfg: Pick<PartsConfig, 'style'>): StyleKey => cfg.style ?? 'real';

export interface Character {
  character_id: string;
  name: string;
  parts_config: PartsConfig;
  updated_at: string;
  expires_at: string;
}

export interface CreateResponse {
  character_id: string;
  access_code: string;
  token: string;
  expires_in: number;
  qr_payload: string;
  created_at: string;
  expires_at: string;
}

export interface AuthResponse {
  token: string;
  expires_in: number;
  character: Character;
}
