export type ReaderStatus =
  | "idle"
  | "analyzing"
  | "reading"
  | "paused"
  | "downloading_model"
  | "error";

export interface OpenWindowItem {
  hwnd: number;
  title: string;
}

export type ReadingContext = "auto" | "chat" | "email" | "book" | "article" | "general";

export interface ReaderState {
  status: ReaderStatus;
  window_title: string;
  locked_window_title?: string;
  detected_context?: Exclude<ReadingContext, "auto">;
  status_note?: string;
  is_locked?: boolean;
  picking_window?: boolean;
  current_sentence: string;
  sentences: string[];
  sentence_index: number;
  total_sentences: number;
  page_count: number;
  error: string;
  download_label: string;
  download_progress: number;
}

export interface VoiceOption {
  id: string;
  label: string;
}

export interface ModelPreset {
  id: string;
  label: string;
}

export interface LoudrConfig {
  vision_provider: "ollama" | "lmstudio" | "gemini" | "openrouter";
  ollama_base_url: string;
  ollama_model: string;
  lmstudio_base_url: string;
  lmstudio_model: string;
  gemini_api_key: string;
  gemini_model: string;
  openrouter_api_key: string;
  openrouter_model: string;
  tts_voice: string;
  tts_speed: number;
  reading_mode: ReadingContext;
  fast_hybrid_mode: boolean;
  describe_images: boolean;
  auto_scroll: boolean;
  invert_scroll: boolean;
  scroll_notches: number;
  max_image_width: number;
}

export interface LocalRunnerStatus {
  running: boolean;
  models: string[];
  error?: string;
}

declare global {
  interface Window {
    loudrDesktop?: {
      backendUrl: string;
      wsUrl: string;
      onResume: (cb: () => void) => () => void;
      resizeHeight: (height: number) => void;
      minimize: () => void;
      close: () => void;
    };
  }
}
