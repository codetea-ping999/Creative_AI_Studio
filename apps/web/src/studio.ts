import type {
  LoraOption,
  MediaType,
  ModelOption,
  PromptFormSubmitValues,
} from "./components/promptFormTypes";

export type JobStatus =
  | "queued"
  | "preparing"
  | "running"
  | "postprocessing"
  | "succeeded"
  | "failed"
  | "cancelled";

export type CreateJobResponse = {
  job_id: string;
  status: JobStatus;
};

export type GenerationRequestSnapshot = {
  media_type: MediaType;
  prompt: string;
  negative_prompt: string | null;
  model_id: string;
  seed: number | null;
  output_format: string | null;
  params: Record<string, unknown>;
};

export type JobResponse = {
  id: string;
  media_type: MediaType;
  project_id: string | null;
  status: JobStatus;
  progress: number;
  error_message: string | null;
  request: GenerationRequestSnapshot;
  result: {
    outputs: string[];
    previews: string[];
    metadata: Record<string, unknown>;
  } | null;
  created_at: string;
  updated_at: string;
};

export type ModelSummary = {
  id: string;
  display_name: string;
  default_params: Record<string, unknown>;
  tags: string[];
  is_available: boolean;
  is_default: boolean;
  runtime_status?: string;
  availability_message?: string;
  supports_negative_prompt?: boolean;
};

export type ModelsResponse = {
  models: ModelSummary[];
};

export type LoraCatalogResponse = {
  items: Array<{
    id: string;
    display_name: string;
    path: string;
    relative_path: string;
  }>;
};

// Gallery assets can be older than the composer's own MediaType union (e.g.
// "text", produced by the Story surface rather than PromptForm) — keep the
// display-facing type a superset instead of forcing every submit form default
// to grow a matching entry.
export type GalleryMediaType = MediaType | "text";

export type GalleryItemResponse = {
  asset_id: string;
  job_id: string;
  project_id: string | null;
  project_name: string | null;
  media_type: GalleryMediaType;
  prompt: string;
  model_id: string;
  output_path: string;
  preview_path: string | null;
  created_at: string;
  updated_at: string;
  quality_score: number | null;
  quality_level: string | null;
  semantic_alignment_score: number | null;
  creative_alignment_score: number | null;
  quality_score_calibrated: number | null;
  semantic_alignment_score_calibrated: number | null;
  creative_alignment_score_calibrated: number | null;
  feedback_count: number;
  average_feedback_quality: number | null;
  reuse_count: number;
  export_count: number;
  variation_index: number | null;
  seed: number | null;
  success: boolean;
  batch_id: string | null;
  batch_label: string | null;
};

export type GalleryAssetDetailResponse = GalleryItemResponse & {
  quality_report: Record<string, unknown>;
  request_snapshot: GenerationRequestSnapshot;
  metadata: Record<string, unknown>;
  feedback_summary: Record<string, unknown>;
  export_paths: string[];
  parent_asset_id: string | null;
  lineage: string[];
  tags: string[];
};

export type GalleryStatsResponse = {
  total_items: number;
  total_by_media_type: Record<string, number>;
  total_by_project: Record<string, number>;
  average_quality_score: number | null;
  total_reuse_count: number;
  total_export_count: number;
};

export type ReuseAssetResponse = {
  asset_id: string;
  job_id: string;
  status: JobStatus;
  project_id: string | null;
};

export type ExportAssetResponse = {
  asset_id: string;
  export_path: string;
  metadata_path: string | null;
};

export type MediaMetrics = {
  total_jobs: number;
  success_rate: number;
  average_quality_score: number | null;
  average_semantic_alignment_score: number | null;
  average_creative_alignment_score: number | null;
  feedback_total: number;
  feedback_coverage_rate: number;
};

export type MetricsSummaryResponse = {
  total_jobs: number;
  succeeded_jobs: number;
  failed_jobs: number;
  running_jobs: number;
  success_rate: number;
  average_quality_score: number | null;
  average_semantic_alignment_score: number | null;
  average_creative_alignment_score: number | null;
  feedback_total: number;
  feedback_coverage_rate: number;
  by_media: Partial<Record<MediaType, MediaMetrics>>;
};

export type ProjectResponse = {
  id: string;
  name: string;
  description: string;
  status: string;
  tags: string[];
  pinned_asset_ids: string[];
  asset_count: number;
  job_count: number;
  cover_asset_path: string | null;
};

export type FeedbackResponse = {
  id: string;
  quality_rating: number;
  semantic_rating: number | null;
  creative_rating: number | null;
};

export type RefreshStudioOptions = {
  preferredAssetId?: string | null;
  preferredJobId?: string | null;
};

export const terminalStatuses = new Set<JobStatus>([
  "succeeded",
  "failed",
  "cancelled",
]);

export const defaultSubmitValues: Record<MediaType, PromptFormSubmitValues> = {
  image: {
    mediaType: "image",
    modelId: "sdxl",
    outputFormat: "png",
    prompt: "",
    negativePrompt: "",
    imageBriefPurpose: "SNS投稿",
    imageBriefSubject: "",
    imageBriefMood: "やわらかい光",
    width: 1024,
    height: 1024,
    steps: 30,
    guidanceScale: 7.5,
    loraPath: "",
    loraScale: 0.8,
    seed: null,
    variationCount: 1,
    durationSeconds: 8,
    extendStrideSeconds: null,
    bpm: 96,
    mood: "dreamy",
    genre: "electronic",
    instruments: "warm analog synth, soft percussion",
    structure: "seamless loop",
    temperature: 1,
    topK: 250,
    topP: 0,
    cameraMotion: "push-in",
    visualStyle: "storyboard",
    meshShape: "auto",
    meshDetail: "medium",
  },
  audio: {
    mediaType: "audio",
    modelId: "musicgen-small",
    outputFormat: "wav",
    prompt: "",
    negativePrompt: "",
    imageBriefPurpose: "SNS投稿",
    imageBriefSubject: "",
    imageBriefMood: "やわらかい光",
    width: 1024,
    height: 1024,
    steps: 30,
    guidanceScale: 3,
    loraPath: "",
    loraScale: 0.8,
    seed: null,
    variationCount: 1,
    durationSeconds: 8,
    extendStrideSeconds: null,
    bpm: 96,
    mood: "dreamy",
    genre: "electronic",
    instruments: "warm analog synth, soft percussion",
    structure: "seamless loop",
    temperature: 1,
    topK: 250,
    topP: 0,
    cameraMotion: "push-in",
    visualStyle: "storyboard",
    meshShape: "auto",
    meshDetail: "medium",
  },
  video: {
    mediaType: "video",
    modelId: "storyboard-video",
    outputFormat: "gif",
    prompt: "",
    negativePrompt: "",
    imageBriefPurpose: "SNS投稿",
    imageBriefSubject: "",
    imageBriefMood: "やわらかい光",
    width: 576,
    height: 320,
    steps: 30,
    guidanceScale: 7.5,
    loraPath: "",
    loraScale: 0.8,
    seed: null,
    variationCount: 1,
    durationSeconds: 4,
    extendStrideSeconds: null,
    bpm: 96,
    mood: "dreamy",
    genre: "electronic",
    instruments: "warm analog synth, soft percussion",
    structure: "seamless loop",
    temperature: 1,
    topK: 250,
    topP: 0,
    cameraMotion: "push-in",
    visualStyle: "storyboard",
    meshShape: "auto",
    meshDetail: "medium",
  },
  "3d": {
    mediaType: "3d",
    modelId: "procedural-mesh",
    outputFormat: "glb",
    prompt: "",
    negativePrompt: "",
    imageBriefPurpose: "SNS投稿",
    imageBriefSubject: "",
    imageBriefMood: "やわらかい光",
    width: 576,
    height: 320,
    steps: 30,
    guidanceScale: 7.5,
    loraPath: "",
    loraScale: 0.8,
    seed: null,
    variationCount: 1,
    durationSeconds: 4,
    extendStrideSeconds: null,
    bpm: 96,
    mood: "dreamy",
    genre: "electronic",
    instruments: "warm analog synth, soft percussion",
    structure: "seamless loop",
    temperature: 1,
    topK: 250,
    topP: 0,
    cameraMotion: "push-in",
    visualStyle: "storyboard",
    meshShape: "auto",
    meshDetail: "medium",
  },
};

export const mediaTypeLabels: Record<MediaType, string> = {
  image: "画像",
  audio: "音声",
  video: "動画",
  "3d": "3D",
};

export function normalizeModelOption(item: ModelSummary): ModelOption {
  return {
    id: item.id,
    displayName: item.display_name,
    defaultParams: item.default_params,
    tags: item.tags,
    isAvailable: item.is_available,
    isDefault: item.is_default,
    runtimeStatus: item.runtime_status ?? (item.is_available ? "ready" : "missing_files"),
    availabilityMessage: item.availability_message ?? "",
    supportsNegativePrompt: item.supports_negative_prompt ?? true,
  };
}

export function normalizeLoraOption(
  item: LoraCatalogResponse["items"][number],
): LoraOption {
  return {
    id: item.id,
    displayName: item.display_name,
    path: item.path,
    relativePath: item.relative_path,
  };
}

export function formatDate(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }

  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleString();
}

export function formatScore(value: number | null | undefined): string {
  return typeof value === "number" ? value.toFixed(1) : "—";
}

export function formatPercent(value: number | null | undefined): string {
  return typeof value === "number" ? `${value.toFixed(1)}%` : "—";
}

/** A 3D model file; browsers cannot draw it as an image, so show its preview still instead. */
export function isModel3DAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.(glb|gltf)$/i.test(pathValue));
}

export function isAudioAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.(wav|mp3|ogg|m4a)$/i.test(pathValue));
}

export function isVideoAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.(gif|mp4|webm|mov)$/i.test(pathValue));
}

// GIF is a video-media asset (storyboard output) but browsers cannot play it in <video>;
// previews must render it with <img>.
export function isPlayableVideoAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.(mp4|webm|mov)$/i.test(pathValue));
}

// Animated GIF (storyboard output). Previews show a still first frame under
// prefers-reduced-motion instead of autoplaying it.
// Output URLs may carry a query string or fragment (e.g. `preview.gif?token=...`), so the
// extension is checked against the URL pathname rather than the raw string.
export function isGifAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.gif$/i.test(assetPathname(pathValue)));
}

function assetPathname(pathValue: string): string {
  try {
    return new URL(pathValue, "http://asset.invalid/").pathname;
  } catch {
    return pathValue.split(/[?#]/, 1)[0];
  }
}

export function isTextAsset(pathValue: string | null | undefined): boolean {
  return Boolean(pathValue && /\.(md|markdown|txt)$/i.test(pathValue));
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function extractQualityReport(
  metadata: Record<string, unknown> | null | undefined,
): Record<string, unknown> | null {
  if (!metadata) {
    return null;
  }

  const qualityReport = metadata.quality_report;
  return qualityReport && typeof qualityReport === "object"
    ? (qualityReport as Record<string, unknown>)
    : null;
}

export function extractJobQualityScore(job: JobResponse | null): number | null {
  return asNumber(extractQualityReport(job?.result?.metadata)?.quality_score);
}

export function mergeDraftWithDefaults(
  mediaType: MediaType,
  draft?: Partial<PromptFormSubmitValues>,
): PromptFormSubmitValues {
  return {
    ...defaultSubmitValues[mediaType],
    ...draft,
    mediaType,
  };
}

export function createDraftFromRequestSnapshot(
  request: GenerationRequestSnapshot,
): Partial<PromptFormSubmitValues> {
  const params = request.params ?? {};
  if (request.media_type === "image") {
    return {
      mediaType: "image",
      modelId: request.model_id,
      outputFormat: request.output_format ?? "png",
      prompt: request.prompt,
      negativePrompt: request.negative_prompt ?? "",
      width: asNumber(params.width) ?? defaultSubmitValues.image.width,
      height: asNumber(params.height) ?? defaultSubmitValues.image.height,
      steps:
        asNumber(params.num_inference_steps) ??
        asNumber(params.steps) ??
        defaultSubmitValues.image.steps,
      guidanceScale:
        asNumber(params.guidance_scale) ?? defaultSubmitValues.image.guidanceScale,
      loraPath: asString(params.lora_path) ?? "",
      loraScale: asNumber(params.lora_scale) ?? defaultSubmitValues.image.loraScale,
      seed: request.seed,
      variationCount:
        asNumber(params.variation_count) ??
        defaultSubmitValues.image.variationCount,
    };
  }

  if (request.media_type === "audio") {
    return {
      mediaType: "audio",
      modelId: request.model_id,
      outputFormat: request.output_format ?? "wav",
      prompt: request.prompt,
      durationSeconds:
        asNumber(params.duration_seconds) ?? defaultSubmitValues.audio.durationSeconds,
      extendStrideSeconds:
        asNumber(params.extend_stride_seconds) ??
        defaultSubmitValues.audio.extendStrideSeconds,
      guidanceScale:
        asNumber(params.guidance_scale) ?? defaultSubmitValues.audio.guidanceScale,
      bpm: asNumber(params.bpm) ?? defaultSubmitValues.audio.bpm,
      mood: asString(params.mood) ?? defaultSubmitValues.audio.mood,
      genre: asString(params.genre) ?? defaultSubmitValues.audio.genre,
      instruments:
        asString(params.instruments) ?? defaultSubmitValues.audio.instruments,
      structure: asString(params.structure) ?? defaultSubmitValues.audio.structure,
      temperature:
        asNumber(params.temperature) ?? defaultSubmitValues.audio.temperature,
      topK: asNumber(params.top_k) ?? defaultSubmitValues.audio.topK,
      topP: asNumber(params.top_p) ?? defaultSubmitValues.audio.topP,
      seed: request.seed,
    };
  }

  if (request.media_type === "3d") {
    return {
      mediaType: "3d",
      modelId: request.model_id,
      outputFormat: request.output_format ?? "glb",
      prompt: request.prompt,
      negativePrompt: request.negative_prompt ?? "",
      meshShape: asString(params.shape) ?? defaultSubmitValues["3d"].meshShape,
      meshDetail: asString(params.detail) ?? defaultSubmitValues["3d"].meshDetail,
      seed: request.seed,
    };
  }

  return {
    mediaType: "video",
    modelId: request.model_id,
    outputFormat: request.output_format ?? "gif",
    prompt: request.prompt,
    negativePrompt: request.negative_prompt ?? "",
    width: asNumber(params.width) ?? defaultSubmitValues.video.width,
    height: asNumber(params.height) ?? defaultSubmitValues.video.height,
    durationSeconds:
      asNumber(params.duration_seconds) ?? defaultSubmitValues.video.durationSeconds,
    cameraMotion:
      asString(params.camera_motion) ?? defaultSubmitValues.video.cameraMotion,
    visualStyle:
      asString(params.visual_style) ?? defaultSubmitValues.video.visualStyle,
    seed: request.seed,
  };
}
